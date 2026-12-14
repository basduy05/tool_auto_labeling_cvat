"""CLC adapter for original annotation boxes; no IoU score transfer or GT access.

Only a complete, unambiguous bijection with a trusted PAL5 prediction can reuse
its detector features. Two-decimal CVAT export rounding is accepted explicitly;
arbitrary relabel/resize/add/delete edits remain unsupported by this estimator.
"""
import base64
import copy
import math
from pathlib import Path

from autocvat.services import ace_pipeline as PIPE, ace_review as AR, live_prelabel as LP
from m31_core.guards import reject_ground_truth

METHOD = 'clc_annotation_binding_v1'
SCORE_KIND = 'p_tp_clc'
METHODS = ('clc', 'reference', 'annotation', 'vlm')


def method(value='clc'):
    if value not in METHODS:
        raise AR.ReviewError(400, 'ANNOTATION_SCORING_METHOD', 'Chọn scoring_method clc, reference, annotation hoặc vlm; không tự đổi bộ chấm.')
    return value


def geometry_matches(original, source):
    if not isinstance(original, list) or not isinstance(source, list) or len(original) != 4 or len(source) != 4:
        return False
    def number(v):
        return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
    if not all(number(v) for v in original+source):
        return False
    # Exact source geometry, or the documented 2-decimal CVAT serialization.
    return all(abs(a-b)<=1e-6 for a,b in zip(original,source)) or all(abs(a-round(b,2))<=1e-8 for a,b in zip(original,source))


def bind(rt, image, annotation, source):
    if source.get('weights_sha256') != rt.manifest.get('weights_sha256') or source.get('round_id') != rt.manifest.get('round_id'):
        raise ValueError('Đặc trưng không thuộc checkpoint/vòng của CLC.')
    if source.get('image_sha256') != image['sha256'] or (source.get('image_width'),source.get('image_height')) != (image['width'],image['height']):
        raise ValueError('Ảnh hoặc kích thước không khớp nguồn đặc trưng.')
    boxes, features = annotation['boxes'], source.get('boxes') or []
    if len(boxes) != len(features):
        raise ValueError('Tập annotation đã thêm/bớt box so với prediction PAL5; correction estimator chưa hỗ trợ tập này.')
    if not boxes:
        raise ValueError('Không có box để chấm CLC; không coi ảnh trống là ảnh sạch hoặc công sửa 0.')
    identities=[b.get('box_id') for b in boxes]
    if any(not isinstance(i,str) or not i for i in identities) or len(set(identities)) != len(identities):
        raise ValueError('Box ID thiếu hoặc trùng.')
    used=set();bound=[];pairs=[]
    for box in boxes:
        if box.get('issues') or box.get('rotation',0) or not LP.finite_box(box,image['width'],image['height']):
            raise ValueError('Box có lớp/hình học chưa hỗ trợ; không gán điểm thay thế.')
        matches=[i for i,b in enumerate(features) if b.get('class_name')==box.get('class_name') and geometry_matches(box.get('xyxy'),b.get('xyxy'))]
        if len(matches)!=1 or matches[0] in used:
            raise ValueError('Lớp/tọa độ không khớp duy nhất với box PAL5. Không dùng IoU để mượn confidence/count hoặc điểm CLC.')
        i=matches[0];feature=features[i]
        conf,count=feature.get('conf'),feature.get('pre_nms_count')
        if isinstance(conf,bool) or not isinstance(conf,(int,float)) or not math.isfinite(conf) or not 0<=conf<=1 or type(count) is not int or count<0:
            raise ValueError('Nguồn PAL5 thiếu confidence/pre_nms_count hợp lệ.')
        used.add(i);bound.append({**copy.deepcopy(feature),'box_id':box['box_id'],'xyxy':list(box['xyxy'])})
        pairs.append({'box_id':box['box_id'],'feature_box_id':feature['box_id']})
    record=copy.deepcopy(source);record.update(image_id=image['image_id'],boxes=bound)
    return record,pairs


def process(rt,image,annotation,data,*,cache_path=None,loader=None):
    """Extract features only from S1 or the profile's validated live detector, then use unchanged scorers."""
    reject_ground_truth(annotation)
    source=rt.record_for_hash(image['sha256']) if callable(getattr(rt,'record_for_hash',None)) else None
    origin='s1'
    if source is None:
        try:
            live=AR.live_info(rt)
        except (AR.ReviewError,AttributeError,ValueError) as exc:
            raise ValueError('Chưa có đặc trưng S1 hoặc bộ trích live hợp lệ cho CLC.') from exc
        if live.get('status')!='available':
            raise ValueError('Ảnh chưa có S1 và bộ trích live chưa sẵn sàng; không tự chuyển sang đối chiếu model.')
        if cache_path and Path(cache_path).is_file():
            cached=AR._read_json(Path(cache_path))
            if (cached.get('image_sha256')==image['sha256'] and cached.get('weights_sha256')==rt.manifest.get('weights_sha256') and
                    cached.get('extensions',{}).get('live',{}).get('validation_report_sha256')==live.get('validation_report_sha256') and
                    cached.get('extensions',{}).get('live',{}).get('variant')==live.get('variant')):
                source=cached
        if source is None:
            _,pixels=LP.decode_image(base64.b64encode(data).decode())
            mapping=rt.manifest['extensions']['p1']['detector_class_mapping']
            detector=(loader or LP.load_detector)(Path(live['weights_path']),rt.manifest['weights_sha256'],mapping)
            if not LP._DETECT_LOCK.acquire(timeout=120):
                raise ValueError('Detector PAL5 đang bận; thử lại sau.')
            try:
                passes=LP.run_passes(detector,pixels,rt.manifest)
            finally:
                LP._DETECT_LOCK.release()
            extraction=LP.with_counts(passes,rt.manifest,live['variant'])
            source=LP.build_record(rt.manifest,image['image_id'],data,image['width'],image['height'],extraction,
                                   LP.extractor_identity(rt.manifest,live['variant']),live['validation_report_sha256'])
            if cache_path:
                Path(cache_path).parent.mkdir(parents=True,exist_ok=True)
                AR._write_json(Path(cache_path),source)
        origin='validated_live'
    record,pairs=bind(rt,image,annotation,source)
    stages=PIPE.stages_blank()
    stages['input']=PIPE._stage('ok',f'{len(record["boxes"])} box annotation khớp duy nhất nguồn đặc trưng PAL5.')
    stages['prelabel']=PIPE._stage('not_applicable','Giữ nguyên annotation đầu vào; chỉ xác minh nguồn đặc trưng, không thay bằng prediction khác.')
    out={'image_id':image['image_id'],'image_width':image['width'],'image_height':image['height'],
         'prediction':copy.deepcopy(record['boxes']),'model':{'checkpoint_sha256':record['weights_sha256']}}
    result=PIPE.score_and_route(rt,record,out,stages)
    result['scorer']={'estimator_id':rt.model.estimator_id,'score_kind':SCORE_KIND,'clc_params_sha256':rt.clc_sha,'calibration_status':'uncalibrated'}
    result['feature_binding']={'method':METHOD,'source':origin,'image_sha256':image['sha256'],
        'checkpoint_sha256':record['weights_sha256'],'geometry_rule':'exact_or_cvat_2_decimal_roundtrip','pairs':pairs,
        'note':'Không chấm annotation đã thêm/bớt/đổi lớp/chỉnh vị trí bằng đặc trưng của box khác.'}
    return result
