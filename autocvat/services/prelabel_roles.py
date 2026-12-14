"""YOLO11s produces boxes; frozen PAL5 audits them. No GT/CLC feature borrowing."""
from autocvat.services import annotation_reference as MODELS, annotation_review as AUDIT
from autocvat.services import ace_pipeline as PIPE, live_prelabel as LP

MODES = ('yolo11s_pal5', 'yolo11s_vlm', 'pal5_prelabel', 'pal5_clc')


def mode(rt, requested=None):
    selected = requested or rt.profile.get('prelabel_pipeline') or 'pal5_clc'
    if selected not in MODES:
        raise ValueError('Pipeline tạo nhãn không hợp lệ.')
    return selected


def status(rt):
    out = {'default_pipeline': mode(rt), 'generator': {}, 'evaluator': {}}
    for key, role in [('generator','prelabel_detector'), ('evaluator','annotation_detector')]:
        try:
            info = MODELS.status(rt, role=role)
            out[key] = {'status':'ok', 'message':info['name'] + ' đã xác minh checkpoint.', 'name':info['name'], 'checkpoint_sha256':info['sha256'],
                        'supported_classes':info['supported_classes']} if info else {'status':'missing','message':'Chưa cấu hình model.'}
        except (ValueError, OSError) as exc:
            out[key] = {'status':'missing','message':str(exc)}
    if out['generator'].get('checkpoint_sha256') == out['evaluator'].get('checkpoint_sha256') and out['generator'].get('checkpoint_sha256'):
        out['evaluator'] = {'status':'incompatible','message':'Model tạo nhãn và model đánh giá phải khác checkpoint.'}
    return out


def original_boxes(rt, image, image_id, *, loader=None, store=None, sensitivity_scan=False):
    generator = MODELS.status(rt, role="prelabel_detector")
    if generator is None:
        raise ValueError("Chưa cấu hình YOLO11s tạo nhãn.")

    if sensitivity_scan:
        # Additional, lower-confidence proposals for review only, cached separately.
        generator["config"]["conf"] = min(.15, generator["config"]["conf"] * .6)

    def generate_once():
        generated = MODELS.run(generator, image, loader=loader)
        boxes = [{"box_id": f"{image_id}:yolo11s:{i:04d}", "class_name": b["class_name"],
                  "xyxy": list(b["xyxy"])} for i, b in enumerate(generated["prediction"])]
        return boxes, generated["model"]

    return store(generator, generate_once) if store else generate_once()


def generate_and_vlm(rt, data, image, info, *, loader=None, store=None, **options):
    from autocvat.services import vlm_review
    boxes, model = original_boxes(rt, image, info["image_id"], loader=loader, store=store)
    result = vlm_review.process(rt.root, image=info, annotation={"boxes": boxes}, data=data, **options)
    result["model"] = model
    result["stages"]["prelabel"] = PIPE._stage("ok" if boxes else "no_detection", f"YOLO11s · {len(boxes)} box gốc.")
    return result


def generate_and_audit(rt, data, image, image_id, *, loader=None, store=None):
    h,w = image.shape[:2]
    stages = PIPE.stages_blank()
    stages['input'] = PIPE._stage('ok', f'Ảnh {w}×{h}; chưa ghi CVAT.')
    out = {'image_id':image_id, 'image_sha256':LP.sha256_bytes(data),'image_width':w,'image_height':h,
           'model':{}, 'extractor':{'status':'not_applicable','message':'Đánh giá theo ảnh, lớp đối tượng và tọa độ nhãn.'},
           'prediction':[], 'score':None, 'correction':None, 'scoring_method':'annotation',
           'scorer':{'estimator_id':AUDIT.METHOD,'score_kind':AUDIT.SCORE_KIND,'clc_params_sha256':None,'validated':False}}
    original = []
    try:
        original, out['model'] = original_boxes(rt, image, image_id, loader=loader, store=store)
        out['prediction'] = [dict(b) for b in original]
        stages['prelabel'] = PIPE._stage('ok' if original else 'no_detection',f'YOLO11s đã tạo {len(original)} box; PAL5 chỉ đánh giá.')
        audited = AUDIT.audit(rt, {'image_id':image_id,'width':w,'height':h},
                              {'boxes':original,'source_model':out['model']}, data, loader=loader)
        if audited is None:
            raise ValueError('Bộ đánh giá chưa bật.')
        audited['stages']['prelabel'] = stages['prelabel']
        # This pre-label tab sends original detections. Repairs are reviewed in
        # the XML workspace; do not silently send a reusable but uncorrected box.
        decision = audited['decision']
        decision['draft']['Hybrid'] = [b['box_id'] for b in decision['boxes'] if b.get('suggested_action') == 'keep']
        if decision.get('route') == 'Hybrid' and not decision['draft']['Hybrid']:
            decision.update(route='Manual', route_vi='Manual — vẽ lại')
            decision['recommendation'] = {'status':'suggested','text':'Chưa có box giữ nguyên; xuất XML để duyệt gợi ý sửa.'}
            decision['reasons'] = [{'code':'REPAIRS_REQUIRE_XML_REVIEW', 'text':'Có vị trí có thể giữ nhưng chưa có box dùng nguyên; xuất XML và duyệt gợi ý sửa trước khi áp dụng.'}]
            audited['stages']['routing'] = PIPE._stage('ok','Chưa có box dùng nguyên; chọn Manual hoặc xuất XML để duyệt gợi ý sửa.')
        return AUDIT.image_label_payload({**out, **audited, 'model':out['model'], 'scoring_method':'annotation'})
    except (ValueError, OSError, RuntimeError) as exc:
        if stages['prelabel']['status'] == 'not_run':
            stages['prelabel'] = PIPE._stage('failed',str(exc))
        stages['scoring'] = PIPE._stage('unsupported',str(exc))
        stages['routing'] = PIPE._stage('blocked','Chưa đánh giá được; không tự gửi box hoặc thay model.')
        stages['n_boxes'] = len(original)
        boxes = [{**b,'p_tp':None,'review_hints':[]} for b in original]
        out['decision'] = PIPE._route(rt, stages, image_id=image_id, score_status='unavailable', score_row=None,
                                     ace_boxes=boxes, correction=None,width=w,height=h,block_reasons=[str(exc)])
        out['decision']['scorer'] = dict(out['scorer'])
        return AUDIT.image_label_payload({**out,'stages':stages,'outcome':'TECHNICAL_ERROR'})


def generate_pal5(rt, data, image, image_id, *, loader=None):
    """PAL5 produces a reviewable draft only; never score its own predictions."""
    from autocvat.services import ops_route_service as OPS
    from m31_core.ace import ops_route as OR
    h,w = image.shape[:2]
    stages = PIPE.stages_blank()
    stages['input'] = PIPE._stage('ok',f'Ảnh {w}×{h}; chưa ghi CVAT.')
    out = {'image_id':image_id,'image_sha256':LP.sha256_bytes(data),'image_width':w,'image_height':h,
           'model':{},'prediction':[],'score':None,'correction':None,'scoring_method':'annotation',
           'extractor':{'status':'not_applicable','message':'Chỉ tạo pre-label bằng PAL5.'},
           'scorer':{'estimator_id':None,'score_kind':'not_scored','validated':False}}
    try:
        info = MODELS.status(rt,role='annotation_detector')
        if info is None:
            raise ValueError('Chưa cấu hình checkpoint PAL5.')
        result = MODELS.run(info,image,loader=loader)
        out['model'] = result['model']
        out['prediction'] = [{'box_id':f'{image_id}:pal5:{i:04d}','class_name':b['class_name'],'xyxy':list(b['xyxy'])}
                             for i,b in enumerate(result['prediction'])]
        stages['prelabel'] = PIPE._stage('ok' if out['prediction'] else 'no_detection',f'PAL5 đã tạo {len(out["prediction"])} box; chưa đánh giá nhãn.')
    except (ValueError,OSError,RuntimeError) as exc:
        stages['prelabel'] = PIPE._stage('failed',str(exc))
    stages['scoring'] = PIPE._stage('not_applicable','PAL5 không tự chấm box vừa tạo; cần bạn kiểm tra bản nháp.')
    stages['routing'] = PIPE._stage('not_applicable','Chọn toàn bộ hoặc một phần box sau khi kiểm tra; chỉ ghi khi xác nhận.')
    stages['n_boxes'] = len(out['prediction'])
    decision = OR.decide(image_id=image_id,score_status='unavailable',score_row=None,
        ace={'boxes':out['prediction']},correction=None,policy=OPS._manual_only_policy(),
        classes=rt.manifest['class_names'],width=w,height=h,
        allow_unscored_send=stages['prelabel']['status']=='ok')
    decision['scorer'] = dict(out['scorer'])
    decision['recommendation'] = {'status':'none','text':'Pre-label PAL5 — chưa đánh giá',
                                  'why':'Bạn kiểm tra box và chọn bản nháp; PAL5 không tự xác nhận nhãn của mình.'}
    return AUDIT.image_label_payload({**out,'decision':decision,'stages':stages,
            'outcome':'PAL5_PRELABEL_READY' if stages['prelabel']['status']=='ok' else
                      'NO_DETECTION' if stages['prelabel']['status']=='no_detection' else 'TECHNICAL_ERROR'})


def generate(rt, data, image, image_id, pipeline, *, loader=None, store=None, **options):
    if pipeline == 'yolo11s_vlm':
        if not options.get("cfg"):
            raise ValueError("Qwen3-VL cần phiên Studio có cấu hình hợp lệ.")
        return generate_and_vlm(rt, data, image, loader=loader, store=store, **options)
    if pipeline == 'pal5_prelabel':
        return generate_pal5(rt,data,image,image_id,loader=loader)
    if pipeline == 'yolo11s_pal5':
        return generate_and_audit(rt,data,image,image_id,loader=loader,store=store)
    return PIPE.prelabel_and_route(rt,data,image,image_id,loader=loader)
