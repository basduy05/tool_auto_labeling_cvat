/* AutoCVAT standalone review app: upload -> validate -> preview -> score/route -> draft -> confirm -> CVAT.
   Pure logic (aceAppLogic) is separated from the DOM so it can be tested in Node. Requires ace-status.js. */
(function (global) {
    'use strict';

    // Bộ chấm offers PAL5 and this one Qwen profile. The server still sees the vlm method plus a profile.
    const QWEN_PROFILE='openrouter_38_flash_alibaba';
    const QWEN_QUALITY='vlm_box_quality_v1';
    // Advisory only. A small front view may hide the difference between a bus and a freight cab.
    const SMALL_VEHICLE_MAX_SIDE_PX=64;
    // ------------------------------------------------------------------ pure logic
    const logic = {
        matchesSuggestion(row, hint, cls) {
            if(hint==='__missing')return row?.n_missing_candidates>0 && (!cls||!!row.missing_classes?.includes(cls));
            if(cls&&!row?.classes?.includes(cls)&&!(!hint&&row?.missing_classes?.includes(cls)))return false;
            return !hint||!!row?.hints?.includes(hint);
        },
        effort(row) {
            const metric = row?.before_tool?.metrics?.total_edit_units;
            return metric?.status === 'available' && Number.isFinite(metric.value) && metric.value >= 0 ? metric.value : null;
        },
        ordered(items, src, order='route_priority') {
            const ROUTE_RANK = { Manual: 0, Hybrid: 1, Full: 2 };
            const routeRank = i => {
                const r = i.sources?.[src];
                return (r?.scored && r.suggested_route && ROUTE_RANK[r.suggested_route] !== undefined)
                    ? ROUTE_RANK[r.suggested_route] : 3;
            };
            const metric = i => order === 'quality_asc' ?
                (i.sources[src]?.scored ? i.sources[src]?.before_tool?.quality_score ?? null : null) : logic.effort(i.sources[src]);
            return [...items].sort((a,b) => {
                const name=()=>a.file_name.localeCompare(b.file_name, 'vi') || a.image_id.localeCompare(b.image_id);
                if(order==='name')return name();
                if(order==='route_priority'){
                    const ar=routeRank(a), br=routeRank(b);
                    if(ar!==br)return ar-br;
                }
                const av=metric(a),bv=metric(b);
                if(av==null || bv==null)return av===bv?name():av==null?1:-1;
                return (order==='quality_asc'?av-bv:bv-av) || name();
            });
        },
        candidateIds(result, draft) {
            if (!draft || draft.route !== 'Hybrid') return [];
            const known = new Set((result.missing_candidates || []).map(c => c.candidate_id));
            return [...(draft.addedIds || [])].filter(id => known.has(id));
        },
        pendingRepairs(result, draft) {
            const sent = logic.sentIds(result.decision, draft);
            return result.decision.boxes.filter(b => {
                if (!sent.has(b.box_id) || !b.requires_edit_review || draft.reviewedOriginal?.has(b.box_id)) return false;
                const e=draft.edits[b.box_id] || {},a=b.suggested_action;
                return ((a==='relabel' || a==='relabel_resize') && (!e.class_name || e.class_name===b.class_name)) ||
                    ((a==='resize' || a==='relabel_resize') && (!e.xyxy || JSON.stringify(e.xyxy)===JSON.stringify(b.xyxy)));
            }).map(b=>b.box_id);
        },
        checkBusTruck(result, draft, box) {
            if(result.scoring_method!=='vlm'||result.vlm_profile!==QWEN_PROFILE||box.verdict!=='KEEP'||
                !['truck','bus'].includes(box.class_name)||!Array.isArray(box.xyxy))return false;
            const [x1,y1,x2,y2]=box.xyxy;
            return x2>x1 && y2>y1 && Math.max(x2-x1,y2-y1)<=SMALL_VEHICLE_MAX_SIDE_PX &&
                !draft.edits?.[box.box_id]?.class_name && !draft.boxChoices?.has(box.box_id) &&
                !draft.reviewedOriginal?.has(box.box_id);
        },
        reviewBoxItems(result, draft, filter) {
            const decision = result.decision, sent = logic.sentIds(decision, draft);
            const pending = new Set(logic.pendingRepairs(result, draft));
            const saved = result.draft?.saved
                ? logic.sentIds(decision, logic.draftFromServer(result)) : null;
            return decision.boxes.map((box, index) => {
                const id = box.box_id, inDraft = sent.has(id);
                const warning = box.requires_edit_review || box.assessment_supported === false ||
                    ['review', 'exclude'].includes(box.decision) || Boolean(box.suggested_action && box.suggested_action !== 'keep');
                const explicit = draft.boxChoices?.get(id) === (inDraft ? 'keep' : 'remove');
                const savedChoice = saved && saved.has(id) === inDraft;
                const repairDone = box.requires_edit_review && inDraft && !pending.has(id);
                const checkClass = inDraft && logic.checkBusTruck(result,draft,box);
                const needsReview = checkClass || Boolean(warning && (pending.has(id) ||
                    !(explicit || repairDone || draft.saved || savedChoice)));
                const matches = filter === '__flagged' ? needsReview :
                    filter === '__kept' ? inDraft : filter === '__excluded' ? !inDraft : true;
                return {box, index, inDraft, needsReview, matches, checkClass};
            });
        },
        // Box ids the draft sends. No route chosen / Manual -> none. A route the decision does not allow sends nothing.
        sentIds(dec, draft) {
            if (!dec || !draft?.route || draft.route === 'Manual' || !dec.allowed_routes?.[draft.route]) return new Set();
            if (draft.route === 'Full') return new Set(dec.draft.Full);
            return new Set([...draft.selected].filter(id => dec.draft.Full.includes(id)));
        },
        // Changing the recommendation is an override. Without a recommendation the choice is the user's (not an override).
        isOverride(dec, draft) {
            if (!dec?.route) return false;
            if (draft.route !== dec.route) return true;
            if (draft.route !== 'Hybrid') return false;
            return [...logic.sentIds(dec, draft)].sort().join('|') !== [...dec.draft.Hybrid].sort().join('|');
        },
        needsReason(dec, draft) {
            return logic.isOverride(dec, draft) || (!dec?.route && ['Full', 'Hybrid'].includes(draft.route));
        },
        toggleCandidate(result, draft, id) {
            if (!result.decision.allowed_routes.Hybrid || !(result.missing_candidates || []).some(c => c.candidate_id === id))
                throw Error('Vùng gợi ý không thuộc lượt chấm hiện tại hoặc không được phép thêm.');
            if (draft.addedIds.has(id)) draft.addedIds.delete(id);
            else {
                // Adding a region preserves exactly what the current draft sends, not the policy's hidden Hybrid set.
                if (draft.route !== 'Hybrid') draft.selected = logic.sentIds(result.decision, draft);
                draft.route = 'Hybrid';draft.addedIds.add(id);
            }
            draft.dirty = true;
        },
        saveIssue(result, draft) {
            if (!draft.route) return {kind:'route',message:'Chọn Full, Hybrid hoặc Manual trước khi lưu.'};
            if (draft.route === 'Hybrid' && !logic.sentIds(result.decision,draft).size && !logic.candidateIds(result,draft).length)
                return {kind:'empty',message:'Nháp Hybrid đang rỗng. Chọn box hoặc vùng cần thêm; nếu vẽ lại thì chọn Manual.'};
            if(result.scoring_method==='vlm'&&draft.route!=='Manual'&&result.decision.boxes.some(b=>b.verdict==='UNCERTAIN'&&!draft.boxChoices.has(b.box_id)))
                return {kind:'pending',message:'Chọn giữ hoặc loại từng box chưa chắc.'};
            const ids = logic.pendingRepairs(result,draft);
            if (ids.length) return {kind:'repairs',ids,message:ids.length+' box đang giữ còn gợi ý sửa chưa duyệt. Dùng gợi ý sửa hoặc xác nhận giữ nhãn gốc trước khi lưu.'};
            if ((logic.needsReason(result.decision,draft) || draft.reviewedOriginal.size) && !draft.reason.trim())
                return {kind:'reason',message:'Ghi rõ vì sao bạn thay đổi gợi ý hoặc giữ box bị cảnh báo.'};
            return null;
        },
        // Giữ / Chọn loại. Leaving a box out of Full turns the draft into Hybrid (never "Full" with a part).
        toggle(dec, draft, boxId) {
            if (!['Full', 'Hybrid'].includes(draft.route) || !dec.allowed_routes[draft.route] || !dec.draft.Full.includes(boxId))
                throw new Error('Box này không chọn được trong tuyến hiện tại.');
            if (draft.route === 'Full') {
                draft.route = 'Hybrid';
                draft.selected = new Set(dec.draft.Full.filter(id => id !== boxId));
                draft.notice = 'Bạn loại một box khỏi Full nên bản nháp chuyển sang Hybrid (chỉ gửi phần đã chọn).';
            } else {
                if (draft.selected.has(boxId)) draft.selected.delete(boxId); else draft.selected.add(boxId);
                draft.notice = logic.sentIds(dec, draft).size ? '' : 'Không còn box nào được giữ: nên chuyển bản nháp sang Manual.';
            }
            draft.dirty = true;
            return draft;
        },
        setRoute(dec, draft, route) {
            draft.route = route || null;
            if (route === 'Hybrid' && !logic.sentIds(dec, draft).size && !draft.addedIds?.size)
                draft.selected = new Set(dec.draft.Hybrid.length ? dec.draft.Hybrid : dec.draft.Full);
            if (route !== 'Hybrid') draft.addedIds?.clear();
            const sent = logic.sentIds(dec, draft);
            if(draft.boxChoices)draft.boxChoices=new Map([...draft.boxChoices].filter(([id,choice])=>
                route!=='Manual'&&(choice==='keep')===sent.has(id)));
            draft.showOriginal = false; draft.notice = ''; draft.dirty = true;
            return draft;
        },
        mark(dec, draft, b) {
            if (!draft.route) return {kind: 'raw', tag: dec.auto_blocked ? 'CHƯA CÓ ĐIỂM' : 'GỐC'};
            if (draft.route === 'Manual') return {kind: 'raw', tag: 'GỐC (không dùng)'};
            if (logic.sentIds(dec, draft).has(b.box_id)) return {kind: 'send', tag: 'GIỮ'};
            if ((b.reason_codes || []).includes('invalid_geometry')) return {kind: 'bad', tag: 'LỖI TOẠ ĐỘ'};
            if (b.decision === 'review') return {kind: 'review', tag: 'CẦN KIỂM TRA (chưa dùng)'};
            return {kind: 'exclude', tag: 'KHÔNG DÙNG'};
        },
        score100(box) {
            return aceScore100(box?.score_kind===QWEN_QUALITY ? box.box_score : aceBoxScore(box));
        },
        boxScoreLabel(box) {
            const score=logic.score100(box);
            if(box?.score_kind===QWEN_QUALITY)return score==null?'Chưa có điểm':score+'/100';
            return box?.verdict || (score==null?'Chưa có điểm':score+'/100');
        },
        boxLine(dec, b) {
            if(b.verdict)return [b.class_name,b.score_kind===QWEN_QUALITY?'Qwen '+logic.boxScoreLabel(b):null,b.verdict,b.evidence].filter(Boolean).join(' · ');
            const scoreBased = ['high_p_tp', 'mid_p_tp', 'low_p_tp', 'high_reference_score', 'mid_reference_score', 'low_reference_score', 'no_score'];
            const codes = dec.auto_blocked || aceBoxScore(b) == null ? (b.reason_codes || []).filter(c => !scoreBased.includes(c)) : b.reason_codes;
            const verdict = aceVerdict(b, dec.auto_blocked), why = aceReasonPlain(codes);
            return `${b.class_name} · ${aceBoxScoreText(b)}${verdict && verdict !== 'Chưa có điểm' ? ' · ' + verdict : ''}${why ? ' (' + why + ')' : ''}`;
        },
        overlayItems(item, source, mode, result, draft) {
            const out = [];
            if (mode === 'original') {
                if (source === 'annotation' || !result) {
                    const assessed = new Map((result?.decision?.boxes || []).map(b => [b.box_id, b]));
                    for (const b of item.annotation_original?.boxes || []) {
                        const bad = (b.issues || []).length > 0;
                        if (!Array.isArray(b.xyxy)) continue;
                        const judged = assessed.get(b.box_id), score = logic.score100(judged);
                        out.push({box_id: b.box_id, xyxy: b.xyxy, kind: bad ? 'bad' : 'raw', label: b.label_raw, confidence: b.confidence,
                            tag: (bad ? 'LỖI: ' + b.issues.join(', ') : 'GỐC') + ` · ${b.label_raw}` + (score == null ? '' : ` · ${judged?.score_kind === 'reference_agreement' ? 'khớp ' : ''}${score}/100`),
                            title: judged ? logic.boxLine(result.decision, judged) : `${b.label_raw} · chưa có điểm`});
                    }
                } else {
                    for (const b of result?.prediction || []) out.push({box_id: b.box_id, xyxy: b.xyxy, kind: 'raw', tag: b.class_name, label: b.class_name, confidence: b.conf,
                        title: result.scoring_method === 'annotation' ? `${b.class_name} · nhãn gốc` :
                            `${b.class_name} · nhãn detector`});
                }
                return out;
            }
            const dec = result?.decision;
            if (!dec || !draft) return out;
            if (draft.route === 'Manual' && !draft.showOriginal) return out;   // Manual: the draft preview has no box
            const sent = logic.sentIds(dec, draft);
            for (const b of dec.boxes) {
                const e = draft.edits[b.box_id];
                const xyxy = (sent.has(b.box_id) && e?.xyxy) || b.xyxy;
                if (!Array.isArray(xyxy) || xyxy.length !== 4) continue;
                const needsEdit = b.score_kind===QWEN_QUALITY && b.decision==='review' && sent.has(b.box_id) &&
                    !e && !draft.reviewedOriginal?.has(b.box_id) && (!draft.boxChoices?.has(b.box_id)||b.requires_edit_review);
                const m = needsEdit ? {kind:'review',tag:'CẦN XEM'} : sent.has(b.box_id) && logic.checkBusTruck(result,draft,b)
                    ? {kind:'review',tag:'XEM LẠI BUS / TRUCK'} : logic.mark(dec, draft, b);
                const s100 = logic.score100(b);
                const grade = e && b.score_kind===QWEN_QUALITY ? 'chưa chấm lại' : s100 == null ? b.verdict || 'chưa có điểm' : s100 + '/100';
                out.push({box_id: b.box_id, xyxy, kind: m.kind,
                    tag: `${m.tag}${sent.has(b.box_id) && e ? ' (đã sửa)' : ''} · ${e?.class_name || b.class_name} · ${grade}`,
                    title: logic.boxLine(dec, b) + (sent.has(b.box_id) && e ? ' · điểm là điểm trước sửa, không còn hợp lệ' : '')});
            }
            return out;
        },
        draftBody(result, draft, source) {
            const sent = logic.sentIds(result.decision, draft);
            const edits = {};
            for (const [id, e] of Object.entries(draft.edits)) if (sent.has(id)) edits[id] = e;
            return {source, result_id: result.result_id, expected_draft_digest: result.draft?.draft_digest || null, route: draft.route,
                selected_box_ids: draft.route === 'Hybrid' ? [...sent] : null,
                override_reason: draft.reason || null, edits,
                reviewed_box_choices:Object.fromEntries([...(draft.boxChoices||[])].filter(([id,choice])=>
                    draft.route!=='Manual'&&result.decision.draft.Full.includes(id)&&(choice==='keep')===sent.has(id))),
                reviewed_original_ids:[...(draft.reviewedOriginal || [])].filter(id=>sent.has(id)),
                added_candidate_ids:logic.candidateIds(result,draft)};
        },
        countsText(result, draft) {
            const dec = result.decision, n = dec.boxes.length;
            const sent = logic.sentIds(dec, draft);
            if (!draft.route) return `Chưa chọn tuyến: chưa dùng box nào (${n} box gốc giữ nguyên).`;
            if (draft.route === 'Manual') return `Manual: bản nháp dùng 0 box, không dùng ${n} box. Annotation gốc không bị xóa.`;
            const nEdit = [...sent].filter(id => draft.edits[id]).length;
            return `${ACE_ROUTE_NAME[draft.route]}: sẽ dùng ${sent.size} box · không dùng ${n - sent.size} box` +
                (logic.candidateIds(result,draft).length ? ` · thêm ${logic.candidateIds(result,draft).length} vùng đã duyệt` : '') +
                (nEdit ? ` · ${nEdit} box đã sửa (điểm cũ của chúng không còn hợp lệ)` : '') + '.';
        },
        metricsText(result) {
            if(result.scoring_method==='vlm'){
                const m=result.assessment.vlm;
                if(result.scorer?.score_kind===QWEN_QUALITY)
                    return 'Qwen chấm lớp và độ khít của từng box gốc trên thang 100. Đề xuất giữ '+(m.counts.KEEP||0)+'/'+m.assessed+' box đã đánh giá. Vùng nghi thiếu được tính riêng.';
                return 'Tỷ lệ giữ nguyên trong số đã đánh giá · '+(m.counts.KEEP||0)+'/'+m.assessed+' box. Còn '+m.uncertain+' box chưa chắc và '+m.uncertain_missing+' vùng nghi thiếu chưa chắc.';
            }
            if (!aceIsScored(result)) return 'Chưa đánh giá: chưa có điểm và chưa ước lượng được công sửa.';
            const im = result.decision.image;
            const label = result.decision.scorer?.score_kind === 'reference_agreement' ? 'box có đối chứng mạnh' : 'box nên giữ';
            return `${im.n_keep}/${im.n_boxes} ${label}. ${aceDecisionScoreHelp(result.decision)}`;
        },
        draftFromServer(result) {
            const dec = result.decision, dr = result.draft || {};
            const route = dr.saved ? dr.route : (dr.route ?? dec.route ?? null);
            const selected = new Set(route === 'Hybrid' ? (dr.selected_box_ids ?? dec.draft.Hybrid) : []);
            return {route, selected, edits: JSON.parse(JSON.stringify(dr.edits || {})), reason: dr.override_reason || '', dirty: false,
                reviewedOriginal:new Set(dr.reviewed_original_ids || []),addedIds:new Set(dr.added_candidate_ids || []),
                boxChoices:new Map(Object.entries(dr.reviewed_box_choices || {})),
                saved: !!dr.saved, showOriginal: false, notice: dr.note || ''};
        },
    };
    global.aceAppLogic = logic;
    if (typeof module !== 'undefined' && module.exports) module.exports = {logic};
    if (typeof document === 'undefined' || global.ACE_APP_NO_BOOT) return;

    // Local web workspace. No CVAT write before reviewed drafts + explicit confirmation.
    const $=id=>document.getElementById(id);
    const el=(tag,text,attrs={})=>{const n=document.createElement(tag);if(text!=null)n.textContent=String(text);
        for(const [k,v] of Object.entries(attrs)){if(k==='onclick')n.addEventListener('click',v);else if(v!=null)n.setAttribute(k,v);}return n;};
    const S={profile:null,uploadProfile:null,dsId:null,summary:null,order:[],cur:null,stop:false,busy:false,step:'datasets',files:{image:[],annotation:[]},
        plan:null,planReady:false,planKey:null,transfer:null,classes:[],pageEpoch:0,preflight:null,
        suggestionPlan:null,suggestionContext:null,omittedTransfer:new Set(),journal:null,cvatAuthRevision:0,cvatAddress:null};
    const METHODS={annotation:'PAL5',vlm:'Qwen · thử nghiệm, chưa kiểm chứng',clc:'CLC theo kế hoạch',reference:'YOLOv8m · đối chiếu'};
    const ACTIONS={keep:'Có đối chứng cùng lớp và vị trí',relabel:'Có thể giữ tọa độ, cần xem lại lớp',
        resize:'Cần xem lại vị trí',relabel_resize:'Cần xem lại cả lớp và vị trí',
        review_duplicate:'Nghi trùng box',review_delete:'Model chưa tìm thấy đối chứng',
        unknown:'Chưa đủ bằng chứng',unsupported:'Lớp hoặc hình học chưa hỗ trợ'};
    const value=v=>v==null?'—':Number(v).toLocaleString('vi-VN',{maximumFractionDigits:1});
    const defaultPipeline='yolo11s_pal5';
    // Retired API evaluators stay here so that saved results keep their names.
    const CLOUD_SCORERS={
        openrouter_38_flash_alibaba:{short:'Qwen Alibaba',name:'Qwen3.8-Flash (Alibaba)'},
        openrouter_38_flash:{short:'OpenRouter',name:'Qwen3.8-Flash API (OpenRouter)'},
        qwencloud_38_flash:{short:'QwenCloud',name:'Qwen3.8-Flash API (QwenCloud)'},
    };
    // Where a cloud evaluator processes the image, as label and value rows.
    const cloudPlace=state=>state.provider_slug?[
        ['Endpoint xử lý ảnh',[state.provider_slug,...(state.provider_ignore||[]).map(slug=>'trừ '+slug)].join(', ')],
        state.zdr_required?['Zero Data Retention','Bắt buộc']:['Lưu dữ liệu','Nhà cung cấp có lưu ảnh và nhãn đã gửi']]:
        [['Khu vực',state.region_label||state.region]];
    // A resumed legacy result keeps its own identity, but cannot add a scorer to the form.
    const scorerOption=([,method,,profile])=>method==='vlm'&&profile===QWEN_PROFILE?profile:'annotation';
    const vlmName=profile=>CLOUD_SCORERS[profile]?.name||
        (profile==='web_8b'?'OpenRouter · phiên cũ':'Qwen3-VL Local · '+profile);
    const scorerName=(choice=scoringChoice)=>choice[1]==='vlm'?vlmName(choice[3])+' · thử nghiệm, chưa kiểm chứng':METHODS[choice[1]];
    const formVlm=()=>$('scoring-method').value===QWEN_PROFILE;
    const formProfile=()=>$('scoring-method').value;
    const usd=(v,digits=6)=>Number(v).toLocaleString('vi-VN',{maximumFractionDigits:digits})+' USD';
    let scoringChoice=['detector','annotation',defaultPipeline];
    const source=()=>scoringChoice[0];
    const selectedMethod=()=>scoringChoice[1];
    const pipeline=()=>scoringChoice[2];
    const contextKey=()=>JSON.stringify([S.dsId,...scoringChoice]);
    const vlmParams=([,method,,profile,runId]=scoringChoice)=>method==='vlm'?{vlm_profile:profile,...(runId?{vlm_run:runId}:{})}:{};
    const statusFor=profile=>api('/m31/ace/vlm/status?vlm_profile='+encodeURIComponent(profile));
    function syncSessions(runId=''){
        const select=$('vlm-run');
        select.replaceChildren();
        if(formProfile()===QWEN_PROFILE)select.append(el('option','Cấu hình hiện tại · Chỉ Qwen tìm vùng thiếu',{value:''}));
        for(const entry of S.summary?.vlm_sessions||[]){
            if(entry.profile===formProfile())
                select.append(el('option',entry.model+' · '+entry.run.slice(0,8)+(entry.missing_source==='qwen'?' · Chỉ Qwen':entry.missing_source==='yolo11s'?' · Cắt từng box':' · Phiên cũ'),{value:entry.run}));
        }
        if(runId&&[...select.options].some(option=>option.value===runId))select.value=runId;
    }
    async function showVlmStatus(){
        const profile=formProfile(),host=$('vlm-status');
        if(profile!==QWEN_PROFILE){host.textContent='Bộ chấm này đã được gỡ. Chỉ xem được kết quả cũ.';return;}
        host.textContent='Đang đọc cấu hình máy chủ…';
        try{
            const state=await statusFor(profile);
            if(profile!==formProfile())return;
            if(state.requires_external_consent){
                const images=S.summary?.n_images||0;
                host.textContent=[
                    'Model · '+state.model,
                    state.prompt_version==='bdd10-class-inventory-v4'
                        ? 'BDD10 · Qwen kiểm tra riêng 10 lớp, chấm từng box /100 và đề xuất sửa trong 1 lần gọi.'
                        : 'Khởi động lại Studio để xem kết quả riêng cho từng lớp BDD10.',
                    'Nhà cung cấp · '+state.provider_label,
                    ...cloudPlace(state).map(row=>row.join(' · ')),
                    state.provider_slug&&'Kiểm tra endpoint · '+(state.route_checked_at?
                        'đạt lúc '+new Date(state.route_checked_at*1000).toLocaleTimeString('vi-VN'):'tự kiểm tra trước khi gửi ảnh'),
                    'Khóa API · '+(state.key_configured?'Đã cấu hình ở máy chủ':'Chưa cấu hình'),
                    'Ảnh và nhãn sẽ được gửi lên dịch vụ cloud. Mỗi lượt đều hỏi lại trước khi gửi.',
                    'Có thể phát sinh phí. Bộ này có '+images+' ảnh, ước tính tối đa '+usd(images*state.max_cost_per_image_usd,3)+'.',
                    'Ngân sách · đã ghi '+usd(state.budget_used_usd,4)+' trên '+usd(state.budget_limit_usd),
                    'Thử nghiệm, chưa kiểm chứng.',
                    state.error,
                ].filter(Boolean).join('\n');
                return;
            }
            host.textContent=state.error||'Chưa đọc được trạng thái bộ chấm Qwen.';
        }catch{host.textContent='Chưa đọc được trạng thái bộ chấm Qwen.';}
    }
    const summaryQuery=(choice=scoringChoice)=>new URLSearchParams({scoring_method:choice[1],prelabel_pipeline:choice[2],...vlmParams(choice)});
    const processBody=()=>({...vlmParams(),source:source(),scoring_method:selectedMethod(),...(source()==='detector'?{prelabel_pipeline:pipeline()}:{})});
    let statusTimer;
    function message(text,error=false,{persist=false}={}){
        const status=$('global-status');
        clearTimeout(statusTimer);
        status.hidden=!text;
        $('global-status-text').textContent=text;
        status.classList.toggle('error',error);
        if(text&&!persist)statusTimer=setTimeout(()=>message(''),error?12000:5500);
    }
    function feedbackContext(extra = {}) {
        return {tab: S.step, dataset_id: S.dsId || '', image_id: S.step === 'review' ? S.cur?.image_id || '' : '', ...extra};
    }
    window.acvStudioContext = feedbackContext;
    function report(error, feature = ''){
        const reportable=feature&&(error.status||error.code)&&!error.reported&&window.acvStudioFeedback?.detected;
        if(reportable)message('');
        else if(!error.reported&&!$('suggestions-dialog').open)message(error.message,true);
        if(error.code?.startsWith('CVAT_'))invalidatePlan();
        if($('suggestions-dialog').open){$('suggestions-note').textContent=error.message;$('suggestions-note').classList.add('err');
            if(['SUGGESTIONS_STALE','SUGGESTIONS_ALREADY_APPROVED'].includes(error.code))S.suggestionPlan=null;}
        if (reportable) window.acvStudioFeedback.detected(feedbackContext({
            feature, detail: error.message, error_code: error.code || 'HTTP_' + error.status, stage: 'request',
        }));
        console.error(error);}
    async function api(path,options={}){let response;try{response=await fetch(path,options);}catch{throw Object.assign(Error('Không kết nối được máy chủ Studio.'),{code:'NETWORK_ERROR'});}
        if(response.status===204)return;
        let data;try{data=await response.json();}catch{throw Object.assign(Error('Máy chủ trả về dữ liệu không hợp lệ.'),{status:response.status,code:'INVALID_RESPONSE'});}
        if(!response.ok){const detail=data?.detail;const error=Error(detail?.message || (typeof detail==='string'?detail:response.statusText));
            error.status=response.status;error.code=detail?.error_code;throw error;}return data;}
    const json=(method,body,headers={})=>({method,headers:{'Content-Type':'application/json',...headers},body:JSON.stringify(body)});
    function invalidatePlan(){S.planReady=false;S.planKey=null;
        $('plan').dataset.stale=String(!!S.plan);refreshApplyButton();}
    function touch(){if(S.busy)return;S.cur.draft.dirty=true;S.cur.draft.saved=false;S.cur.saveIssue=null;rememberReview();invalidatePlan();renderImage();}
    async function run(fn, feature){if(S.busy||frameLoading)return;S.busy=true;document.body.setAttribute('aria-busy','true');message('');
        const controls=[...document.querySelectorAll('[data-action],.dataset-library-card,.dataset-library-delete,#source,#scoring-method,#vlm-run,#prelabel-pipeline,#dataset-files,#annotation-files,#dataset-folder,#dataset-name,#route,#cvat-environment,#cvat-url,#cvat-token,#cvat-auth-type,#cvat-org,#job-id,#task-name,#project-id,#scope,#skip-existing,input[name=target]')];
        const previous=controls.map(n=>[n,n.disabled]);for(const n of controls)n.disabled=true;
        syncReviewActions();
        try{await fn();}catch(error){report(error,feature);}finally{S.busy=false;document.body.removeAttribute('aria-busy');
            for(const [n,d] of previous)if(n.isConnected)n.disabled=d;
            if(S.cur)renderImage();syncPipeline();
            $('btn-approve-suggestions').disabled=!S.suggestionPlan||!selectedSuggestions.size||
                $('suggestion-preview').hasAttribute('aria-busy')||!suggestionImageUrl;
            syncUploadAction();syncReviewActions();renderTransferScope();refreshJournalButtons();
            if(S.step==='import')cacheIntakeFiles();}}
    function guard(id,fn){$(id).addEventListener('click',event=>run(fn,event.currentTarget.textContent.trim()));}
    function goStep(step,{fromHistory=false}={}){
        if(!fromHistory&&history.state?.studioStep!==step){
            history.pushState({studioStep:step,studioPreviousStep:S.step},'');
        }
        if(step==='import')paintIntake();
        if(step!=='review')stopFramePlayback();
        S.step=step;for(const k of ['datasets','import','review','transfer'])$('page-'+k).hidden=k!==step;
        for(const b of document.querySelectorAll('[data-step]')){
            const active=b.dataset.step===step;b.classList.toggle('active',active);
            if(active)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
        }
        const showReport=step==='import'||step==='review';
        $('presence-rail').hidden=showReport;
        document.querySelector('button.profile-presence')?.toggleAttribute('inert',showReport);
        $('studio-report-rail').hidden=!showReport;
        closeStudioMenus();
        syncReviewActions();
        $('page-title').textContent={datasets:'Chọn bộ dữ liệu',import:'Nhập dữ liệu',review:'Đánh giá & duyệt',transfer:'Gửi sang CVAT'}[step];
        if(step==='transfer'){renderTransferScope();if(!$('task-name').value)$('task-name').value=S.summary?.dataset?.name || '';}
        if(step==='datasets'){
            if(reviewSessionId)rememberReview();
            reviewSessionId=null;
            libraryPage=0;renderDatasetLibrary({fromTop:true});
        }
        window.scrollTo({top:0,behavior:'instant'});}
    async function dirtyAllowed(){
        if(!S.cur?.draft?.dirty)return true;
        const accepted=await window.acvConfirm('Bạn muốn lưu bản nháp của ảnh này trước khi tiếp tục?', {
            title:'Chưa lưu bản nháp',okText:'Bỏ thay đổi',alternateText:'Lưu bản nháp',danger:true,safeFocus:true,
        });
        if(accepted==='alternate'){
            if(S.busy){
                try{return await saveDraft();}
                catch(error){report(error,'Lưu bản nháp');return false;}
            }
            let saved=false;
            await run(async()=>{saved=await saveDraft();},'Lưu bản nháp');
            return saved;
        }
        if(accepted)rememberReview({discardDraft:true});
        return accepted;
    }
    async function boot(){
        const [h,profiles]=await Promise.all([api('/health'),api('/m31/ace/profiles')]);
        $('server').textContent='● Localhost · '+(h.device_name || h.device || 'CPU');
        S.uploadProfile=profiles.profiles?.[0]?.name;
        if(!S.uploadProfile)throw Error('Chưa có bộ cấu hình ACE. Kiểm tra configs/ace_profiles.json.');
        S.profile=S.uploadProfile;syncUploadAction();
        $('cvat-url').value=localStorage.getItem('ace_app_cvat_url') || 'http://localhost:8080';syncCvatAddress();
        await Promise.all([refreshDatasetList(),restoreWorkspace()]);
        if(!S.preflight)await preflight();
    }
    async function preflight(){
        if(!S.profile)throw Error('Chưa tải được bộ cấu hình model.');
        S.preflight=await api('/m31/ace/preflight?profile='+encodeURIComponent(S.profile));
        syncPipeline();
    }
    function syncPipeline(){const generate=$('source').value==='detector';$('generator-controls').hidden=!generate;
        const configuredPipeline=$('prelabel-pipeline').value;
        const vlm=formVlm();
        $('active-scorer').textContent='Bộ chấm · '+(CLOUD_SCORERS[scoringChoice[3]]?.short||(selectedMethod()==='vlm'?'Qwen3-VL':'PAL5'));
        $('vlm-settings').hidden=!vlm;
        $('scoring-method').disabled=S.busy;
        $('prelabel-pipeline').disabled=S.busy||vlm;
        if(vlm){
            $('prelabel-pipeline').value=defaultPipeline;
            $('generator-ready').textContent=generate?S.preflight?.prelabel_roles?.generator?.message||'Kiểm tra YOLO11s.':'Dùng nhãn tải lên.';
            return;
        }
        $('scoring-model').textContent=generate
            ? $('prelabel-pipeline').selectedOptions[0]?.textContent || 'Tạo nhãn trước'
            : (METHODS[selectedMethod()] || 'PAL5')+' · Đối chiếu ảnh và nhãn';
        const host=$('generator-ready');host.replaceChildren();
        if(!S.preflight){host.textContent='Chưa tải được cấu hình model.';return;}
        if(!generate){
            const evaluator=S.preflight.prelabel_roles?.evaluator;
            host.textContent=(evaluator?.name || 'PAL5')+' · '+(evaluator?.status==='ok'?'Sẵn sàng':evaluator?.message || 'Chưa sẵn sàng');
        }else if(configuredPipeline==='yolo11s_pal5'){
            for(const [label,k] of [['Model tạo nhãn','generator'],['Model đánh giá','evaluator']]){
                const r=S.preflight.prelabel_roles?.[k];host.appendChild(el('div',label+': '+(r?.name || 'Chưa cấu hình')+' — '+(r?.status==='ok'?'Sẵn sàng':r?.message || 'Chưa sẵn sàng')));}
        }else if(configuredPipeline==='pal5_prelabel'){
            const p=S.preflight.prelabel_roles?.evaluator;
            host.appendChild(el('div','Model tạo nhãn: PAL5 — '+(p?.status==='ok'?'Sẵn sàng':p?.message || 'Chưa sẵn sàng')));
            host.appendChild(el('div','Chỉ tạo pre-label; chưa có điểm chất lượng/công sửa. Kiểm tra box trước khi xác nhận gửi CVAT.'));
        }else{
            const c=S.preflight.components || {};
            host.appendChild(el('div','Model tạo nhãn: PAL vòng 5 — '+(c.detector?.status==='ok'?'Sẵn sàng':'Chưa sẵn sàng')));
            host.appendChild(el('div','Bộ chấm CLC & công sửa — '+(['extractor','scorer','correction','ops_policy'].every(k=>c[k]?.status==='ok')?'Sẵn sàng':'Cần kiểm tra cấu hình model ở bước Nhập dữ liệu')));
        }
    }
    const DS_API='/m31/ace/ds';
    const libraryLabels={demo:'Demo',mine:'Của tôi'};
    let libraryFilter='all';
    let libraryRows=[];
    let libraryPage=0;
    let libraryPageSize=8;
    const libraryClock=new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
    const libraryDate=new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',day:'2-digit',month:'2-digit',year:'numeric'});
    let sampleList;
    let intakeStage='idle';
    let chosenFiles=[];
    let savedIntake;
    let reviewSessionId;
    let pendingIntakeId;
    let intakeValidationShown=false;
    let editSource;
    let coverUrl;
    let annotationSummary;
    let intakeCheck;
    let reviewStorageKey;
    const workspaceKey='ace_studio_workspace_v1';
    const viewerChecks=['show-labels','focus-only','show-excluded'];

    function workspaceSnapshot(){
        if(!reviewStorageKey)return true;
        if(!document.body.dataset.aceReady)return false;
        try{
            if(S.step==='datasets')sessionStorage.removeItem(workspaceKey);
            else if(S.step==='import'){
                sessionStorage.setItem(workspaceKey,JSON.stringify({account:reviewStorageKey,step:S.step,
                    id:savedIntake?.dataset_id,pendingIntakeId,intakeStage,name:$('dataset-name').value,
                    revision:editSource?.revision,intakeFilesKey,scroll:window.scrollY}));
            }else if(S.cur&&S.cur.reviewStorageKey===reviewStorageKey){
                const cur=S.cur;
                sessionStorage.setItem(workspaceKey,JSON.stringify({account:reviewStorageKey,step:S.step,
                    id:S.dsId,name:S.summary.dataset.name,scroll:window.scrollY,source:source(),method:selectedMethod(),...vlmParams(),pipeline:pipeline(),
                    imageId:cur.image_id,draft:cur.draft?.dirty?logic.draftBody(cur.result,cur.draft,source()):null,
                    section:cur.reviewSection,split:$('viewer-split').getAttribute('aria-pressed')==='true',active:cur.active,view:cur.view,preFocusView:cur.preFocusView,
                    seenMissing:[...cur.seenMissing],checks:viewerChecks.map(id=>$(id).checked),
                    filter:$('box-filter').value,lastBoxChoice:cur.lastBoxChoice,reviewScroll:$('review-section-scroll').scrollTop}));
            }else sessionStorage.removeItem(workspaceKey);
            return true;
        }catch{return false;}
    }

    let intakeFilesKey;
    let intakeFileStorage;
    function intakeFilesRequest(mode,operation){
        intakeFileStorage ||= new Promise((resolve,reject)=>{
            const request=indexedDB.open('ace_studio_intake',1);
            request.onupgradeneeded=()=>request.result.createObjectStore('files');
            request.onsuccess=()=>resolve(request.result);
            request.onerror=()=>reject(request.error);
        });
        return intakeFileStorage.then(db=>new Promise((resolve,reject)=>{
            const transaction=db.transaction('files',mode);
            const request=operation(transaction.objectStore('files'));
            transaction.oncomplete=()=>resolve(request.result);
            transaction.onabort=transaction.onerror=()=>reject(transaction.error);
        }));
    }
    function cacheIntakeFiles(){
        if(!reviewStorageKey||!['pick','check'].includes(intakeStage))return;
        intakeFilesKey ||= crypto.randomUUID();
        const key=intakeFilesKey;
        const pack=file=>({file,path:filePath(file)});
        const entry={account:reviewStorageKey,chosen:chosenFiles.map(pack),images:S.files.image.map(pack),
            labels:S.files.annotation.map(pack),validationShown:intakeValidationShown};
        void intakeFilesRequest('readwrite',store=>store.put(entry,key)).catch(()=>{});
    }
    function clearIntakeFiles(){
        const key=intakeFilesKey;
        intakeFilesKey=null;
        if(key)void intakeFilesRequest('readwrite',store=>store.delete(key)).catch(()=>{});
    }
    async function restoreWorkspace(){
        let state;
        try{state=JSON.parse(sessionStorage.getItem(workspaceKey));}catch{return;}
        if(!state)return;
        if(!reviewStorageKey){
            const me=await api('/api/me').catch(()=>null);
            if(!me?.authenticated||me.user?.id==null)return;
            window.dispatchEvent(new CustomEvent('acv:studio-account',{detail:me.account_type+':'+me.user.id}));
        }
        if(state.account!==reviewStorageKey)return;
        const loader=$('review-opening-dialog');
        const status=(step,text)=>{
            $('review-opening-progress').value=step;$('review-opening-status').textContent=text;
        };
        status(0,'Đang khôi phục tiến trình…');
        $('review-opening-dataset').textContent=state.name||'';
        loader.showModal();
        try{
            if(state.step==='import'){
                if(state.id)setSavedIntake(await api(DS_API+'/'+encodeURIComponent(state.id)+'/inputs'));
                else resetIntake('pick');
                pendingIntakeId=state.pendingIntakeId;
                let filesUnavailable=false;
                if(['pick','check'].includes(state.intakeStage)&&state.intakeFilesKey){
                    const entry=await intakeFilesRequest('readonly',store=>store.get(state.intakeFilesKey)).catch(()=>null);
                    filesUnavailable=entry?.account!==reviewStorageKey;
                    if(!filesUnavailable&&(!state.revision||state.revision===savedIntake?.revision)){
                        const unpack=({file,path})=>{
                            if(file instanceof File&&path!==file.name)Object.defineProperty(file,'webkitRelativePath',{value:path});
                            return file;
                        };
                        intakeFilesKey=state.intakeFilesKey;
                        chosenFiles=entry.chosen.map(unpack);
                        paintChosenFileArt(chosenFiles);
                        if(state.intakeStage==='check'){
                            editSource=savedIntake;intakeStage='check';intakeValidationShown=entry.validationShown;
                            S.files={image:entry.images.map(unpack),annotation:entry.labels.map(unpack)};
                            await checkInputs();
                        }
                    }else filesUnavailable=true;
                }
                $('dataset-name').value=state.name||savedIntake?.name||'';
                goStep('import',{fromHistory:true});
                if(filesUnavailable)message('Không khôi phục được tệp đang chọn. Vui lòng chọn lại tệp.',true);
            }else if(state.id&&['review','transfer'].includes(state.step)){
                await openDataset(state.id,{discardConfirmed:true,resume:state,onOpening:status,fromHistory:true});
                const cur=S.cur;
                if(cur?.image_id===state.imageId){
                    viewerChecks.forEach((id,index)=>{$(id).checked=state.checks[index];});
                    $('box-filter').value=state.filter;
                    cur.lastBoxChoice=state.lastBoxChoice;
                    cur.seenMissing=new Set(state.seenMissing);
                    $('viewer-split').setAttribute('aria-pressed',String(Boolean(state.split)));
                    selectReviewSection(state.section);
                    Object.assign(cur,{active:state.active,view:state.view,preFocusView:state.preFocusView});
                    renderOverlay();
                    $('review-section-scroll').scrollTop=state.reviewScroll;
                }
                if(state.step==='transfer')goStep('transfer',{fromHistory:true});
            }
            history.replaceState({...history.state,studioStep:S.step},'');
            window.scrollTo({top:state.scroll||0,behavior:'instant'});
        }catch(error){
            resetIntake();
            goStep('datasets',{fromHistory:true});
            history.replaceState({...history.state,studioStep:S.step},'');
            message('Không thể mở lại tiến trình. '+error.message,true);
        }finally{loader.close();}
    }

    function readReviewProgress(){
        if(!reviewStorageKey)return {};
        try{return JSON.parse(localStorage.getItem(reviewStorageKey))||{};}
        catch{return {};}
    }
    function writeReviewProgress(id,progress){
        if(!reviewStorageKey)return false;
        const entries=readReviewProgress();
        if(progress)entries[id]=progress;
        else delete entries[id];
        try{localStorage.setItem(reviewStorageKey,JSON.stringify(entries));return true;}
        catch{return false;}
    }
    function rememberReview({discardDraft=false}={}){
        const cur=S.cur;
        if(!cur||!reviewStorageKey||cur.reviewStorageKey!==reviewStorageKey)return;
        const pending=reviewItems().some(item=>!hasApprovedDraft(item));
        const draft=cur.draft?.dirty&&!discardDraft?logic.draftBody(cur.result,cur.draft,source()):null;
        return writeReviewProgress(S.dsId,pending||draft?{
            imageId:cur.image_id,fileName:cur.item.image.file_name,source:source(),method:selectedMethod(),...vlmParams(),pipeline:pipeline(),draft,updatedAt:Date.now(),
        }:null);
    }
    window.addEventListener('acv:studio-account',event=>{
        const key=event.detail?'ace_review_progress_v1:'+event.detail:null;
        if(key===reviewStorageKey)return;
        previewOriginals.clear();
        prefetchedReviewItems.clear();
        if(!reviewStorageKey&&S.cur&&!S.cur.reviewStorageKey){
            S.cur.reviewStorageKey=key;
        }
        reviewStorageKey=key;
        rememberReview();
        if(libraryRows.length)renderDatasetLibrary();
        if(key)void restoreScoringProgress();
    });

    function datasetImage(id,image,thumbnail=false,revision='original'){
        return DS_API+'/'+encodeURIComponent(id)+'/image/'+encodeURIComponent(image)+
            (thumbnail?'?thumbnail=true&rev='+encodeURIComponent(revision):'');
    }
    function renderDatasetLibrary({fromTop=false}={}){
        const grid=$('dataset-library-grid');
        grid.replaceChildren();
        const progress=readReviewProgress();
        const rows=libraryRows.filter(row=>libraryFilter==='all'||libraryFilter===row.scope)
            .sort((a,b)=>(Date.parse(b.created_at)||0)-(Date.parse(a.created_at)||0));
        const pages=Math.max(1,Math.ceil(rows.length/libraryPageSize));
        libraryPage=Math.min(libraryPage,pages-1);
        $('dataset-library-pager').hidden=pages===1;
        $('dataset-library-prev').disabled=libraryPage===0;
        $('dataset-library-next').disabled=libraryPage===pages-1;
        $('dataset-library-page').textContent='Trang '+(libraryPage+1)+' / '+pages;
        $('dataset-library-status').textContent=rows.length?'':'Chưa có bộ dữ liệu trong mục này.';
        const start=libraryPage*libraryPageSize;
        for(const row of rows.slice(start,start+libraryPageSize)){
            const photo=el('div',null,{class:'dataset-library-photo'});
            const src=row.scope==='demo'?DS_API+'/samples/'+row.key+'/preview':
                row.cover_image_id?datasetImage(row.dataset_id,row.cover_image_id,true,row.revision):'';
            if(src)photo.append(el('img',null,{src,alt:'',loading:'lazy',decoding:'async'}));
            if(libraryLabels[row.scope])photo.append(el('span',libraryLabels[row.scope],{class:'dataset-type'}));
            photo.append(el('span',row.n_images+' ảnh'));
            const caption=el('div',null,{class:'dataset-library-caption'});
            const name=el('strong');
            if(progress[row.dataset_id]){
                const indicator=el('span',null,{title:'Tiến trình chưa hoàn thành',role:'img','aria-label':'Tiến trình chưa hoàn thành'});
                indicator.innerHTML=window.acvIcon('history');
                indicator.firstElementChild.classList.add('dataset-resume-icon');
                name.append(indicator);
            }
            name.append(row.name);
            caption.append(name);
            const created=new Date(row.created_at||'');
            if(Number.isFinite(created.getTime())){
                const when=el('time',null,{datetime:row.created_at});
                when.append(el('span',libraryDate.format(created)));
                if(row.created_at.includes('T'))when.append(el('span',libraryClock.format(created)));
                caption.append(when);
            }
            const button=el('button',null,{type:'button',class:'dataset-library-card','data-tip':'Mở '+row.name+' · '+row.n_images+' ảnh.',
                'data-dataset-scope':row.scope,onclick:()=>{
                void run(()=>chooseLibraryDataset(row),'Mở bộ dữ liệu');
            }});
            const entry=el('div',null,{class:'dataset-library-entry'});
            button.append(photo,caption);
            entry.append(button);
            if(row.can_delete){
                const label='Xóa bộ dữ liệu '+row.name;
                const remove=el('button',null,{type:'button',class:'dataset-library-delete','aria-label':label,title:label,onclick:()=>{
                    void run(()=>deleteLibraryDataset(row),'Xóa bộ dữ liệu');
                }});
                remove.innerHTML=window.acvIcon('trash');
                entry.append(remove);
            }
            grid.append(entry);
        }
        if(fromTop)grid.parentElement.scrollTop=0;
    }
    function fitDatasetLibrary(){
        const count=Number(getComputedStyle($('dataset-library-grid')).getPropertyValue('--dataset-columns'));
        const size=count*2;
        if(!size||size===libraryPageSize)return;
        libraryPage=Math.floor(libraryPage*libraryPageSize/size);
        libraryPageSize=size;
        if(libraryRows.length)renderDatasetLibrary();
    }
    async function refreshDatasetList(){
        fitDatasetLibrary();
        $('dataset-library-status').textContent='Đang tải danh sách bộ dữ liệu…';
        try{
            sampleList ||= api(DS_API+'/samples').catch(error=>{sampleList=null;throw error;});
            const [list,demos]=await Promise.all([api(DS_API),sampleList]);
            libraryRows=[...(demos.samples||[]).map(row=>({...row,scope:'demo'})),...(list.datasets||[])];
            renderDatasetLibrary();
        }catch(error){
            $('dataset-library-status').textContent=error.message;
        }
    }
    async function chooseLibraryDataset(row,{guided=false}={}){
        const progress=readReviewProgress()[row.dataset_id];
        let action;
        if(progress&&!guided){
            const dialog=$('review-resume-dialog');
            $('review-resume-detail').textContent=row.name+' · Ảnh đang làm: '+progress.fileName;
            action=await new Promise(resolve=>{
                dialog.returnValue='cancel';
                dialog.addEventListener('close',()=>resolve(dialog.returnValue),{once:true});
                dialog.showModal();
            });
            if(action!=='continue'&&action!=='restart')return;
        }
        if(action){
            const loader=$('review-opening-dialog');
            $('review-opening-dataset').textContent=row.name;
            const updateStatus=(step,text)=>{
                $('review-opening-progress').value=step;
                $('review-opening-status').textContent=text;
            };
            updateStatus(0,'Đang tải bộ dữ liệu…');
            loader.showModal();
            try{
                await openDataset(row.dataset_id,{discardConfirmed:true,resume:action==='continue'?progress:null,onOpening:updateStatus});
                resetIntake();
            }finally{loader.close();}
            return;
        }
        message('Đang nạp dữ liệu…',false,{persist:true});
        const data=await api(DS_API+'/'+row.dataset_id+'/inputs');
        setSavedIntake(data);
        message('Đã nạp dữ liệu.');
        goStep('import');
    }
    function setSavedIntake(data){
        resetIntake();
        savedIntake=data;
        $('dataset-name').value=data.name;
        intakeStage='saved';
        paintIntake();
    }
    $('review-opening-dialog').addEventListener('cancel',event=>event.preventDefault());
    async function deleteLibraryDataset(row){
        if(!(await window.acvConfirm('Xóa “'+row.name+'” khỏi thư viện?',{title:'Xóa bộ dữ liệu',okText:'Xóa bộ dữ liệu',danger:true})))return;
        await api(DS_API+'/'+row.dataset_id,{method:'DELETE'});
        previewOriginals.clear();
        prefetchedReviewItems.clear();
        writeReviewProgress(row.dataset_id,null);
        if(savedIntake?.dataset_id===row.dataset_id)resetIntake();
        if(reviewSessionId===row.dataset_id)reviewSessionId=null;
        if(S.dsId===row.dataset_id){
            S.cur?.viewport?.destroy();
            Object.assign(S,{dsId:null,summary:null,cur:null,plan:null,transfer:null,journal:null,order:[]});
            S.pageEpoch++;
            invalidatePlan();
            $('ds-title').textContent='Chưa chọn bộ dữ liệu';
            $('sec-image').hidden=true;
        $('review-frame-panel').hidden=true;
            $('image-list').replaceChildren();
            resetReviewHistory();
            renderFrameTimeline([]);
            $('counts').textContent='';
            $('dataset-effort').replaceChildren();
            $('plan').replaceChildren();
            $('apply-status').replaceChildren();
            renderDatasetStats();
        }
        libraryRows=libraryRows.filter(item=>item.dataset_id!==row.dataset_id);
        renderDatasetLibrary();
        message('Đã xóa bộ dữ liệu.');
    }
    function syncUploadAction(){
        const confirmed=intakeStage==='saved';
        const name=$('dataset-name').value.trim();
        const nameChanged=confirmed&&savedIntake.can_edit&&name!==savedIntake.name;
        $('btn-upload').hidden=confirmed&&!nameChanged;
        $('btn-upload').disabled=S.busy||!name||(!confirmed&&(!S.files.image.length||(!S.uploadProfile&&!editSource)));
        $('btn-review-dataset').hidden=!confirmed||nameChanged;
        $('btn-review-dataset').disabled=S.busy||nameChanged;
        $('btn-prepare-dataset').disabled=S.busy||!chosenFiles.length;
    }
    const IMAGE_FILE=/\.(jpe?g|png|bmp|webp)$/i;
    const LABEL_FILE=/\.(xml|json|txt|jsonl|names)$/i;
    const ZIP_FILE=/\.zip$/i;
    const MAX_SELECTED_BYTES=1024*1024*1024;
    const MAX_SELECTED_FILES=1000;
    const filePath=file=>file.webkitRelativePath || file.name;
    const filename=file=>filePath(file).split('/').pop();
    const pictureType=path=>({jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',bmp:'image/bmp',webp:'image/webp'})[path.split('.').pop().toLowerCase()];
    let unzipModule;
    let previewKind;
    let previewSelecting=false;
    const previewSelection=new Set();
    const PREVIEW_PAGE_SIZE=30, LABEL_PREVIEW_BYTES=8192, LABEL_PREVIEW_LINES=40;
    let previewPage=0;
    const thumbnailCache=new WeakMap();
    let thumbnailQueue=Promise.resolve();

    function localThumbnail(file){
        if(!thumbnailCache.has(file)){
            const task=thumbnailQueue.then(async()=>{
                const bitmap=await createImageBitmap(file);
                try{
                    const scale=Math.min(1,320/bitmap.width,180/bitmap.height);
                    const canvas=document.createElement('canvas');
                    canvas.width=Math.max(1,Math.round(bitmap.width*scale));
                    canvas.height=Math.max(1,Math.round(bitmap.height*scale));
                    canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);
                    return await new Promise(resolve=>canvas.toBlob(resolve,'image/webp',0.76));
                }finally{bitmap.close();}
            }).catch(()=>null);
            thumbnailCache.set(file,task);
            thumbnailQueue=task;
        }
        return thumbnailCache.get(file);
    }
    let previewUrls=[];

    function resetIntake(stage='idle'){
        clearIntakeFiles();
        chosenFiles=[];
        paintChosenFileArt([]);
        S.files={image:[],annotation:[]};
        intakeStage=stage;savedIntake=null;editSource=null;
        intakeCheck=null;annotationSummary=null;intakeValidationShown=false;pendingIntakeId=null;
        $('dataset-name').value='';
        $('dataset-save-progress').hidden=true;
        paintIntake();
    }

    async function editInputs(){
        if(!savedIntake?.can_edit)return;
        editSource=savedIntake;
        S.files={
            image:editSource.images.map(image=>({...image,name:image.path_in_upload,serverImageId:image.image_id})),
            annotation:editSource.annotation_files.map(file=>({...file,serverLabelId:file.id})),
        };
        intakeStage='check';
        intakeValidationShown=false;
        await checkInputs();
    }

    function previewImage(file, confirmed, thumbnail=false){
        if(confirmed||file.serverImageId){
            const saved=confirmed?savedIntake:editSource;
            return datasetImage(saved.dataset_id,file.image_id,thumbnail,saved.revision);
        }
        return URL.createObjectURL(file);
    }

    function labelIssues(){
        if(intakeStage!=='saved')return intakeValidationShown ? intakeCheck?.labelErrors || [] : [];
        const validation=savedIntake.validation;
        return validation.label_errors || (!validation.n_annotated ? validation.errors || [] : []);
    }

    function paintIntake(){
        const confirmed=intakeStage==='saved';
        $('dataset-intake-empty').hidden=intakeStage!=='idle';
        $('btn-cancel-intake').hidden=intakeStage==='idle';
        $('dataset-pick-panel').hidden=intakeStage!=='pick';
        $('dataset-pick-actions').hidden=intakeStage!=='pick';
        $('dataset-pick-count').textContent=chosenFiles.length?chosenFiles.length+' tệp đã chọn':'Chưa chọn tệp';
        const reviewingInputs=confirmed||intakeStage==='check';
        $('dataset-input-summary').hidden=!reviewingInputs;
        $('dataset-input-checks').hidden=!$('dataset-save-progress').hidden||(!confirmed&&(intakeStage!=='check'||!intakeValidationShown));
        $('dataset-name-form').hidden=!reviewingInputs;
        $('dataset-name').readOnly=confirmed&&!savedIntake.can_edit;
        $('btn-change-input').hidden=confirmed;
        $('btn-change-input').textContent=editSource?'Bỏ thay đổi':'Chọn lại tệp';
        $('dataset-confirmed-actions').hidden=!reviewingInputs;
        $('btn-edit-images').hidden=confirmed&&!savedIntake.can_edit;
        $('btn-edit-labels').hidden=confirmed&&!savedIntake.can_edit;
        if(coverUrl){URL.revokeObjectURL(coverUrl);coverUrl=null;}
        const images=confirmed?savedIntake.images:S.files.image;
        const labels=confirmed?savedIntake.annotation_files:S.files.annotation;
        const cover=$('dataset-cover');
        cover.hidden=!images.length;
        if(images.length){
            cover.src=previewImage(images[0],confirmed);
            if(!confirmed&&!images[0].serverImageId)coverUrl=cover.src;
        }else cover.removeAttribute('src');
        $('dataset-image-total').textContent=images.length+' ảnh';
        $('dataset-image-card').disabled=!images.length;
        const labelCard=$('dataset-label-card');
        const labelErrors=labels.length?labelIssues():[];
        const canReplace=!confirmed||savedIntake.can_edit;
        const replace=labelErrors.length&&canReplace;
        labelCard.dataset.count=labels.length;
        if(replace)labelCard.removeAttribute('aria-haspopup');
        else labelCard.setAttribute('aria-haspopup','dialog');
        labelCard.classList.toggle('has-error',labelErrors.length>0);
        $('dataset-label-hint').textContent=replace?'Nhấn vào để tải lại nhãn':'Nhấn vào để xem nhãn';
        const labelStatus=$('dataset-label-error');
        labelStatus.hidden=!labelErrors.length;
        labelStatus.textContent=labelErrors.length?'Lỗi nhãn · '+labelErrors.join(' · ')+(replace?' Nhấn vào khung để tải lại.':''):'';
        $('dataset-label-section').hidden=confirmed&&!labels.length&&!canReplace;
        $('dataset-input-summary').classList.toggle('dataset-images-only',$('dataset-label-section').hidden);
        $('annotation-drop-zone').hidden=labels.length>0;
        labelCard.hidden=!labels.length;
        $('dataset-image-card').classList.toggle('is-confirmed',confirmed);
        labelCard.classList.toggle('is-confirmed',confirmed&&!labelErrors.length);
        const detail=confirmed?{classes:savedIntake.input_classes||[],count:savedIntake.validation?.n_boxes||0}:annotationSummary;
        $('dataset-label-total').textContent=detail?.classes.length||0;
        $('dataset-label-boxes').textContent=detail?.count||0;
        $('dataset-label-files').textContent=labels.length;
        const checks=$('dataset-input-checks');
        const issues=confirmed?[...(savedIntake.validation.errors||[]),
            ...(savedIntake.validation.images_without_annotation?.length?[savedIntake.validation.images_without_annotation.length+' ảnh chưa có nhãn.']:[])]:intakeCheck?.messages||[];
        const valid=confirmed?!savedIntake.validation.errors?.length&&!labelErrors.length:Boolean(intakeCheck?.valid);
        checks.dataset.valid=String(valid);
        const head=confirmed?'Đã nạp dữ liệu · '+savedIntake.name:valid?'Dữ liệu đầu vào hợp lệ':'Cần kiểm tra dữ liệu đầu vào';
        checks.replaceChildren(el('strong',head),...issues.filter(issue=>!labelErrors.includes(issue)).map(issue=>el('p',issue)));
        if(!confirmed&&images.length>30)checks.append(el('p','Studio sẽ tự chia ảnh theo tên tệp, tối đa 30 ảnh mỗi bộ.'));
        if(confirmed&&savedIntake.split_notice)checks.append(el('p',savedIntake.split_notice));
        if(confirmed&&!labels.length)checks.append(el('p','Bộ này chưa có nhãn.'));
        if(confirmed&&savedIntake.changed_images!=null){
            const changed=savedIntake.changed_images, removed=savedIntake.removed_images;
            checks.append(el('p',(changed?changed+' ảnh mới hoặc thay đổi cần chấm và duyệt lại.':'Kết quả của các ảnh hiện có được giữ lại.')+
                (removed?' Đã bỏ '+removed+' ảnh khỏi bộ.':'')));
        }
        syncUploadAction();
    }

    function releasePreviews(){
        previewUrls.forEach(url=>URL.revokeObjectURL(url));
        previewUrls=[];
    }

    function renderFilePreview(){
        releasePreviews();
        const confirmed=intakeStage==='saved', gallery=previewKind==='image';
        const files=confirmed?(gallery?savedIntake.images:savedIntake.annotation_files):S.files[previewKind];
        const list=$('dataset-files-list');
        const scroll=list.scrollTop;
        list.replaceChildren();
        list.classList.toggle('is-gallery',gallery);
        $('dataset-files-title').textContent=(gallery?'Ảnh':'Tệp nhãn')+' trong bộ · '+files.length;
        const totals=$('dataset-preview-label-totals');
        totals.hidden=gallery;
        const classCount=confirmed?savedIntake.input_classes.length:annotationSummary?.classes.length||0;
        const labelCount=confirmed?savedIntake.validation.n_boxes:annotationSummary?.count||0;
        $('preview-label-classes').textContent=classCount;
        $('preview-label-boxes').textContent=labelCount;
        $('preview-label-count').textContent=files.length;
        const pages=gallery?Math.max(1,Math.ceil(files.length/PREVIEW_PAGE_SIZE)):1;
        previewPage=Math.min(previewPage,pages-1);
        const start=previewPage*PREVIEW_PAGE_SIZE;
        $('dataset-preview-pager').hidden=pages<2;
        $('dataset-preview-page').textContent='Trang '+(previewPage+1)+' / '+pages;
        $('dataset-preview-prev').disabled=previewPage===0;
        $('dataset-preview-next').disabled=previewPage===pages-1;
        const canEdit=!confirmed||savedIntake.can_edit;
        $('dataset-preview-add').hidden=!gallery||!canEdit;
        $('dataset-preview-add-folder').hidden=!gallery;
        $('dataset-preview-select').hidden=!gallery||!canEdit;
        refreshPreviewSelection();
        const visibleFiles=gallery?files.slice(start,start+PREVIEW_PAGE_SIZE):files;
        for(const [i,file] of visibleFiles.entries()){
            const offset=start+i;
            const row=el('li'), meta=el('div',null,{class:'dataset-file-meta'});
            const name=confirmed?(gallery?file.file_name:file.name):filename(file);
            if(gallery){
                const img=el('img',null,{class:'dataset-file-thumb',alt:'',loading:'lazy',decoding:'async'});
                if(confirmed||file.serverImageId)img.src=previewImage(file,confirmed,true);
                else void localThumbnail(file).then(blob=>{
                    if(!blob||!img.isConnected)return;
                    const url=URL.createObjectURL(blob);
                    previewUrls.push(url);
                    img.src=url;
                });
                meta.append(img);
            }
            const description=el('div');
            description.append(el('strong',(offset+1)+'. '+name));
            if(!gallery&&file.size!=null)description.append(el('div',Math.ceil(file.size/1024)+' KB',{class:'note'}));
            meta.append(description);
            row.append(meta);
            if(canEdit&&gallery&&previewSelecting){
                const tick=el('input',null,{type:'checkbox',class:'dataset-image-tick','aria-label':'Chọn '+name});
                tick.checked=previewSelection.has(offset);
                tick.onchange=()=>{
                    if(tick.checked)previewSelection.add(offset);
                    else previewSelection.delete(offset);
                    refreshPreviewSelection();
                };
                meta.addEventListener('click',()=>tick.click());
                row.classList.add('is-selectable');
                row.append(tick);
            }else if(canEdit){
                const actions=el('div',null,{class:'dataset-file-actions'});
                if(!gallery){
                    const change=previewIconButton('refresh','Thay '+name,()=>choosePreviewFiles('files',offset));
                    actions.append(change);
                }
                const remove=previewIconButton(gallery?'trash':'x','Xóa '+name,()=>removePreviewFiles([offset]));
                remove.classList.add('remove-preview');
                actions.append(remove);
                row.append(actions);
            }
            if(!gallery){
                const detail=el('details',null,{class:'dataset-file-text'});
                const pre=el('pre','Đang đọc…',{class:'dataset-file-fulltext'});
                detail.append(el('summary',file.reconstructed?'Xem XML dựng lại từ nhãn đã lưu':'Xem nội dung tệp'),pre);
                detail.addEventListener('toggle',async()=>{
                    if(!detail.open||detail.dataset.loaded)return;
                    detail.dataset.loaded='true';
                    try{
                        let content=file;
                        const persisted=confirmed?savedIntake:file.serverLabelId!=null?editSource:null;
                        const url=persisted?DS_API+'/'+persisted.dataset_id+'/inputs/'+file.id+'?preview=true':'';
                        if(persisted){
                            const response=await fetch(url);
                            if(!response.ok)throw Error('Không đọc được tệp.');
                            content=await response.blob();
                        }
                        const excerpt=(await content.slice(0,LABEL_PREVIEW_BYTES+1).text()).split(/\r?\n/);
                        const clipped=content.size>LABEL_PREVIEW_BYTES||excerpt.length>LABEL_PREVIEW_LINES;
                        pre.textContent=excerpt.slice(0,LABEL_PREVIEW_LINES).join('\n')+(clipped?'\n…':'');
                    }catch(error){pre.textContent=error.message;delete detail.dataset.loaded;}
                });
                row.append(detail);
            }
            list.append(row);
        }
        list.scrollTop=scroll;
    }

    function previewIconButton(icon,caption,action){
        const button=el('button',null,{type:'button',title:caption,'aria-label':caption});
        button.innerHTML=icon==='x'?
            '<svg class="acv-ic" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>':
            window.acvIcon(icon);
        button.onclick=action;
        return button;
    }

    function refreshPreviewSelection(){
        const select=$('dataset-preview-select'), count=previewSelection.size;
        select.setAttribute('aria-pressed',String(previewSelecting));
        select.querySelector('span').textContent=count?'Bỏ chọn ('+count+')':'Chọn';
        $('dataset-preview-delete').hidden=$('dataset-preview-select').hidden;
        $('dataset-preview-delete').disabled=!count||S.busy;
    }

    async function removePreviewFiles(offsets){
        if(S.busy||!offsets.length)return;
        const kind=previewKind;
        const noun=kind==='image'?'ảnh':'tệp nhãn';
        const confirm=await window.acvConfirm('Xóa '+offsets.length+' '+noun+' khỏi bản xác nhận?', {
            title:'Xóa '+noun,okText:'Xóa',danger:true,safeFocus:true
        });
        if(!confirm)return;
        await run(async()=>{
            if(intakeStage==='saved')await editInputs();
            const removed=new Set(offsets);
            S.files[kind]=S.files[kind].filter((_,index)=>!removed.has(index));
            previewSelection.clear();
            previewSelecting=false;
            intakeValidationShown=false;
            await checkInputs();
        },'Xóa '+noun);
        if(previewDialog.open)renderFilePreview();
    }

    async function unzipSelection(file, filter){
        unzipModule ||= import('/m31/ace/app/fflate-0.8.4.js').catch(error=>{unzipModule=null;throw error;});
        await unzipModule;
        const data=new Uint8Array(await file.arrayBuffer());
        return new Promise((resolve,reject)=>{
            window.fflate.unzip(data,{filter},(error,entries)=>error?reject(error):resolve(entries));
        });
    }

    async function classifyFiles(selected, kind, onProgress){
        const picked={image:[],annotation:[]};
        let bytes=0, expanded=0, entries=0, count=0;
        async function add(file, depth){
            const path=filePath(file).replaceAll('\\','/');
            if(path.startsWith('/') || path.split('/').includes('..'))throw Error('Đường dẫn trong ZIP không hợp lệ.');
            if(path.split('/').some(p=>p.startsWith('__MACOSX') || p.startsWith('.')) || /(?:^|\/)readme\.txt$/i.test(path))return;
            if(ZIP_FILE.test(path)){
                if(depth>2 || file.size>MAX_SELECTED_BYTES)throw Error('ZIP quá lớn hoặc lồng quá nhiều cấp.');
                try{
                    const archive=await unzipSelection(file,entry=>{
                        if(++entries>10000)throw Error('ZIP chứa quá nhiều mục.');
                        if(![IMAGE_FILE,LABEL_FILE,ZIP_FILE].some(pattern=>pattern.test(entry.name)))return false;
                        expanded+=entry.originalSize;
                        if(expanded>MAX_SELECTED_BYTES)throw Error('Tổng dung lượng ảnh và nhãn vượt 1 GB.');
                        return true;
                    });
                    for(const [name,data] of Object.entries(archive)){
                        const prefix=path.includes('/')?path.slice(0,path.lastIndexOf('/')+1):'';
                        await add(new File([data],prefix+name,{type:pictureType(name)||''}),depth+1);
                    }
                }catch(error){throw Error('Không đọc được '+path+'. '+error.message);}
                return;
            }
            const detected=IMAGE_FILE.test(path)?'image':LABEL_FILE.test(path)?'annotation':'';
            if(!detected || (kind && detected!==kind))return;
            if(++count>MAX_SELECTED_FILES)throw Error('Mỗi bộ hỗ trợ tối đa 1.000 tệp ảnh và nhãn.');
            bytes+=file.size;
            if(bytes>MAX_SELECTED_BYTES)throw Error('Tổng dung lượng ảnh và nhãn vượt 1 GB.');
            picked[detected].push(file);
        }
        for(const [index,file] of selected.entries()){
            await add(file,0);
            onProgress(Math.round((index+1)/selected.length*100));
        }
        return picked;
    }

    async function inspectLabels(files){
        const classes=new Set(), types=new Set(), imageNames=new Set(), issues=[];
        let count=0;
        for(const file of files){
            const path=filename(file), ext=path.split('.').pop().toLowerCase();
            try{
                const text=await file.text();
                if(/^(classes\.txt|obj\.names)$/i.test(path)){
                    text.split(/\r?\n/).map(line=>line.trim()).filter(Boolean).forEach(name=>classes.add(name));
                    continue;
                }
                types.add(ext);
                if(ext==='xml'){
                    const xml=new DOMParser().parseFromString(text,'application/xml');
                    if(xml.documentElement.tagName!=='annotations'||xml.querySelector('parsererror'))throw Error('không phải XML CVAT hợp lệ');
                    xml.querySelectorAll('image').forEach(image=>imageNames.add(image.getAttribute('name')||''));
                    xml.querySelectorAll('labels > label > name').forEach(node=>classes.add(node.textContent));
                    xml.querySelectorAll('image > box').forEach(box=>{classes.add(box.getAttribute('label'));count++;});
                }else if(ext==='json'){
                    const coco=JSON.parse(text);
                    if(!Array.isArray(coco.images)||!Array.isArray(coco.annotations))throw Error('thiếu mục images hoặc annotations của COCO');
                    coco.images.forEach(image=>imageNames.add(image.file_name||''));
                    (coco.categories||[]).forEach(category=>classes.add(category.name));
                    count+=coco.annotations.length;
                }else if(ext==='txt'){
                    imageNames.add(path);
                    const lines=text.trim().split(/\r?\n/).filter(Boolean);
                    if(!files.some(item=>/^(classes\.txt|obj\.names)$/i.test(filename(item))))
                        lines.forEach(line=>classes.add('ID '+line.trim().split(/\s+/)[0]));
                    count+=lines.length;
                }else if(ext==='jsonl'){
                    for(const line of text.split(/\r?\n/).filter(line=>line.trim())){
                        const record=JSON.parse(line);
                        imageNames.add(record.image_id||'');
                        for(const box of record.boxes||[]){classes.add(box.class_name);count++;}
                    }
                }else throw Error('đặt tên danh sách lớp YOLO là obj.names hoặc classes.txt');
            }catch(error){issues.push(path+' · '+error.message);}
        }
        if(types.size>1)issues.push('Chỉ dùng một định dạng nhãn trong mỗi bộ dữ liệu.');
        if(files.length&&!types.size)issues.push('Thiếu tệp nhãn của ảnh. Danh sách lớp chỉ chứa tên lớp.');
        return {classes:[...classes].filter(Boolean).sort(),count,imageNames,issues};
    }

    async function checkInputs(){
        const {image,annotation}=S.files;
        const saved=annotation.filter(file=>file.serverLabelId!=null);
        if(saved.length && saved.length===editSource.annotation_files.length && saved.length===annotation.length){
            annotationSummary={classes:editSource.input_classes,count:editSource.validation.n_boxes,
                imageNames:new Set(editSource.images.filter(row=>row.has_annotation).map(row=>row.file_name)),issues:[]};
        }else{
            const readable=await Promise.all(annotation.map(async file=>{
                if(file.serverLabelId==null)return file;
                const response=await fetch(DS_API+'/'+editSource.dataset_id+'/inputs/'+file.id);
                if(!response.ok)throw Error('Không đọc được '+file.name+'.');
                return new File([await response.blob()],file.name);
            }));
            annotationSummary=await inspectLabels(readable);
        }
        const labelErrors=[...annotationSummary.issues];
        const messages=[];
        const names=image.map(file=>filename(file));
        if(!names.length)messages.unshift('Thiếu ảnh. Bộ dữ liệu cần ít nhất một ảnh.');
        if(new Set(names).size!==names.length)messages.push('Có ảnh trùng tên. Bỏ hoặc đổi tên ảnh trùng trước khi lưu.');
        let missing=0;
        if(annotationSummary.imageNames.size&&names.length){
            const stem=name=>String(name).split(/[\\/]/).pop().replace(/\.[^.]+$/,'');
            const labelled=new Set([...annotationSummary.imageNames].map(stem));
            missing=names.filter(name=>!labelled.has(stem(name))).length;
            if(missing===names.length)labelErrors.push('Nhãn không khớp tên bất kỳ ảnh nào trong bộ.');
        }else if(annotation.length&&!labelErrors.length&&!annotationSummary.imageNames.size)labelErrors.push('Tệp nhãn không có thông tin ghép với ảnh.');
        const valid=names.length>0&&!messages.length&&!labelErrors.length;
        if(valid&&missing)messages.push(missing+'/'+names.length+' ảnh chưa có nhãn khớp.');
        if(!annotation.length)messages.push('Chưa có tệp nhãn. Bạn có thể bổ sung trước hoặc sau khi xác nhận.');
        intakeCheck={valid,messages,labelErrors};
        paintIntake();
    }

    function intakeProgress(percent,text){
        $('dataset-input-checks').hidden=true;
        $('dataset-save-progress').hidden=false;
        $('upload-progress').value=percent;
        $('upload-progress-percent').textContent=percent+'%';
        if($('upload-progress-label').textContent!==text)$('upload-progress-label').textContent=text;
    }

    async function addFiles(kind, selected, replaceLabels=false, replaceIndex=null){
        const files=[...selected];
        if(!files.length)return;
        const label='Đang nhận diện ảnh và tệp nhãn…';
        intakeProgress(0,label);
        const found=await classifyFiles(files,kind,percent=>intakeProgress(percent,label))
            .finally(()=>{
                $('dataset-save-progress').hidden=true;
                paintIntake();
            });
        if(!found.image.length&&!found.annotation.length)throw Error('Không tìm thấy tệp ảnh hoặc tệp nhãn phù hợp.');
        if(replaceIndex!==null){
            if(found.annotation.length!==1)throw Error('Chọn một tệp nhãn để thay thế.');
            const replacement=filePath(found.annotation[0]);
            if(S.files.annotation.some((file,index)=>index!==replaceIndex&&filePath(file)===replacement))
                throw Error('Bộ dữ liệu đã có một tệp nhãn khác cùng tên.');
        }
        const next={};
        for(const type of ['image','annotation']){
            const retained=(kind||editSource)&&!(replaceLabels&&type==='annotation')?S.files[type]:[];
            const combined=new Map(retained.filter((_,index)=>type!=='annotation'||index!==replaceIndex)
                .map(file=>[filePath(file),file]));
            for(const file of found[type])combined.set(filePath(file),file);
            next[type]=[...combined.values()];
        }
        const combined=[...next.image,...next.annotation];
        if(combined.length>MAX_SELECTED_FILES || combined.reduce((sum,file)=>sum+file.size,0)>MAX_SELECTED_BYTES)
            throw Error('Mỗi bộ hỗ trợ tối đa 1.000 tệp, tổng dung lượng tối đa 1 GB.');
        S.files=next;
        intakeValidationShown=false;
        intakeStage='check';
        const name=$('dataset-name');
        if(!editSource&&(!kind || (kind==='image' && !name.value))){
            const base=files[0].webkitRelativePath?.split('/')[0] || filename(files[0]).replace(/\.[^.]+$/,'');
            name.value=base.slice(0,120);
        }
        await checkInputs();
    }

    function uploadDataset(form,setProgress,datasetId){
        return new Promise((resolve,reject)=>{
            const request=new XMLHttpRequest();
            request.open(datasetId?'PUT':'POST',datasetId?DS_API+'/'+datasetId+'/inputs':DS_API);
            request.responseType='json';
            request.upload.onprogress=event=>{
                if(event.lengthComputable)setProgress(Math.round(event.loaded/event.total*100));
            };
            request.upload.onload=()=>setProgress(100);
            request.onload=()=>{
                const body=request.response;
                if(request.status>=200 && request.status<300 && body?.dataset)return resolve(body);
                const detail=body?.detail;
                reject(Object.assign(Error(detail?.message || (typeof detail==='string'?detail:'Không lưu được bộ dữ liệu.')),
                    {status:request.status,code:detail?.error_code}));
            };
            request.onerror=()=>reject(Object.assign(Error('Mất kết nối khi tải bộ dữ liệu.'),{code:'NETWORK_ERROR'}));
            request.send(form);
        });
    }

    async function upload(){
        const name=$('dataset-name').value.trim();
        if(intakeStage==='saved'){
            if(!savedIntake.can_edit||name===savedIntake.name)return;
            await editInputs();
            $('dataset-name').value=name;
        }
        if(intakeStage!=='check')return;
        const {image,annotation}=S.files;
        if(!name||(!S.uploadProfile&&!editSource)||!(await dirtyAllowed()))return;
        intakeValidationShown=true;
        paintIntake();
        if(!intakeCheck?.valid||!image.length)return;
        const form=new FormData();
        form.append('profile',S.uploadProfile);
        form.append('name',name);
        form.append('validate_input','1');
        if(!editSource)form.append('pending_intake','1');
        if(editSource)form.append('revision',editSource.revision);
        for(const file of [...image,...annotation]){
            if(file.serverImageId)form.append('keep_images',file.serverImageId);
            else if(file.serverLabelId!=null)form.append('keep_labels',file.serverLabelId);
            else form.append('files',file,filePath(file));
        }
        const start=performance.now();
        intakeProgress(0,'Đang gửi tệp…');
        try{
            const created=await uploadDataset(form,percent=>{
                intakeProgress(percent,percent<100?'Đang gửi tệp…':'Đã nhận tệp, đang kiểm tra và nạp dữ liệu…');
            },editSource?.dataset_id);
            intakeProgress(100,'Đã nạp dữ liệu.');
            const total=created.total_images??created.n_images;
            const splitNotice=created.parts?.length>1?
                'Đã chia '+total+' ảnh thành '+created.parts.length+' bộ ('+created.parts.map(part=>part.n_images).join(' + ')+' ảnh). Sang bước 2 để mở phần đầu. Các phần còn lại sẽ xuất hiện trong thư viện.':'';
            window.acvTrack?.('Tải dataset',name+' · '+total+' ảnh','',performance.now()-start,'ok');
            savedIntake=created.inputs;
            savedIntake.split_notice=splitNotice;
            if(!editSource)pendingIntakeId=savedIntake.dataset_id;
            editSource=null;
            $('dataset-name').value=savedIntake.name;
            intakeStage='saved';
            clearIntakeFiles();
            chosenFiles=[];
            S.files={image:[],annotation:[]};
            if(S.dsId===savedIntake.dataset_id){
                await openDataset(S.dsId,{discardConfirmed:true,activate:false});
            }
            void refreshDatasetList();
            message(splitNotice||'Đã nạp dữ liệu.');
        }catch(error){
            if(!['DS_INVALID_LABEL','GROUND_TRUTH_FORBIDDEN','DS_REPLACE_LABELS'].includes(error.code))throw error;
            intakeCheck={...intakeCheck,valid:false,labelErrors:[error.message]};
        }finally{
            $('dataset-save-progress').hidden=true;
            paintIntake();
        }
    }
    async function openDataset(id,{discardConfirmed=false,activate=true,resume=null,onOpening,fromHistory=false}={}){
        if(!id)throw Error('Chưa chọn bộ dữ liệu.');
        if(!discardConfirmed&&!(await dirtyAllowed()))return;
        stopFramePlayback();resetReviewHistory();
        const configuredPipeline=[...$('prelabel-pipeline').options].some(option=>option.value===resume?.pipeline)
            ? resume.pipeline : defaultPipeline;
        const initial=resume?.method==='vlm'?[resume.source,'vlm','yolo11s_vlm',resume.vlm_profile,resume.vlm_run]:
            ['annotation','annotation',configuredPipeline];
        const initialQuery=String(summaryQuery(initial));
        const summary=await api('/m31/ace/ds/'+id+'?'+initialQuery);
        onOpening?.(1,'Đang nạp cấu hình chấm điểm…');
        previewOriginals.clear();
        prefetchedReviewItems.clear();
        S.cur?.viewport?.destroy();S.cur=null;S.dsId=id;S.pageEpoch++;S.plan=null;S.transfer=null;S.journal=null;
        S.omittedTransfer.clear();S.suggestionPlan=null;$('plan').replaceChildren();$('apply-status').replaceChildren();
        S.summary=summary;invalidatePlan();refreshJournalButtons();
        S.classes=S.summary.dataset.validation.model_classes || [];
        S.profile=S.summary.dataset.profile;
        $('ds-title').textContent=S.summary.dataset.name;
        $('sec-image').hidden=true;
        $('review-frame-panel').hidden=true;
        const useLabels=resume?.source!=='detector'&&summary.dataset.validation.n_annotated;
        scoringChoice=[useLabels?'annotation':'detector',...initial.slice(1)];
        resetScoringForm();
        await preflight();
        resetReviewHistory();renderDataset();
        if(activate&&!onOpening)goStep('review',{fromHistory});
        if(S.order.length){
            const resumeId=resume?.imageId;
            const hasResumeImage=S.order.includes(resumeId);
            onOpening?.(2,hasResumeImage?'Đang khôi phục tiến trình duyệt…':'Đang tải thông tin ảnh đầu tiên…');
            await openImage(hasResumeImage?resumeId:S.order[0],true,hasResumeImage?resume.draft:null,
                ()=>onOpening?.(3,'Đang tải ảnh gốc…'));
            if(resumeId&&!hasResumeImage)message('Ảnh bạn đang làm không còn trong danh sách. Đã mở ảnh đầu tiên.',true);
        }
        if(activate){
            onOpening?.(4,'Đã mở bộ dữ liệu.');
            reviewSessionId=id;
            if(onOpening)goStep('review',{fromHistory});
        }
        const stored=localStorage.getItem('ace_web_transfer_'+id);
        if(stored){try{S.transfer=JSON.parse(stored);
            $('cvat-token').value='';$('cvat-url').value=S.transfer.cvat_url;$('cvat-org').value=S.transfer.organization || '';
            $('cvat-auth-type').value='auto';S.cvatAuthRevision++;syncCvatAddress();
            refreshJournalButtons();
            const j=await api('/m31/ace/ds/'+id+'/cvat/journal/'+S.transfer.plan_id);showJournal(j);
            if(!['verified','undone','failed'].includes(j.phase))message('Lần gửi trước cần đối soát. Mở bước Gửi sang CVAT và nhập lại token để kiểm tra.',true);}
            catch(error){message('Có thông tin lần gửi trước; hãy đối soát trước khi gửi tiếp.',true);}}
    }
    async function reloadSummary(){prefetchedReviewItems.clear();const key=contextKey();const r=await api('/m31/ace/ds/'+S.dsId+'?'+summaryQuery());
        if(contextKey()!==key)return;prefetchedReviewItems.clear();S.summary=r;renderDataset();}
    const reviewItems=()=>S.summary?.items || [];
    const resultFor=item=>item.sources[source()];
    const hasApprovedDraft=item=>resultFor(item)?.draft_saved || item.other_approved_sources?.includes(source());
    const isUnprocessed=item=>(!resultFor(item)||(selectedMethod()==='vlm'&&!resultFor(item)?.scored))&&!hasApprovedDraft(item);
    const suggestionEligible=item=>{
        const r=resultFor(item);
        return r?.scored && ['annotation','vlm'].includes(r.scoring_method) && !r.draft_saved;
    };
    function nextReviewImage(wrap=false){
        const index=S.order.indexOf(S.cur?.image_id);
        const order=S.order.slice(index+1);
        if(wrap && index>0)order.push(...S.order.slice(0,index));
        const pending=new Set(reviewItems().filter(item=>resultFor(item)&&!resultFor(item).draft_saved).map(item=>item.image_id));
        return order.find(id=>pending.has(id));
    }
    function syncTransferShortcut(){
        const items=reviewItems();
        const allApproved=items.length>0&&items.every(item=>resultFor(item)?.draft_saved);
        $('btn-transfer').hidden=!allApproved||Boolean(S.cur?.draft?.dirty)||Boolean(scoringJob||submittingScore);
        $('btn-transfer').disabled=S.busy;
    }
    function syncReviewActions(){
        const items=reviewItems(),hasData=Boolean(S.summary);
        $('review-empty').hidden=Boolean(S.cur);
        $('review-empty-label').textContent=hasData?'Chọn ảnh trong danh sách để bắt đầu duyệt.':'Chọn bộ dữ liệu để xem ảnh và duyệt nhãn';
        $('review-empty').querySelector('[data-open-import]').hidden=hasData;
        const reportAvailable=hasData && (S.step==='review'||savedIntake?.dataset_id===S.dsId);
        $('studio-report-data').hidden=!reportAvailable;
        $('studio-report-empty').hidden=reportAvailable;
        $('studio-report-image').hidden=!reportAvailable||!S.cur?.result;
        $('class-report-panel').hidden=!hasData;
        $('export-menu').hidden=false;
        if(!hasData && !$('dataset-stats').childElementCount)renderDatasetStats();
        for(const id of ['image-search','filter','route-filter','class-filter','hint-filter','image-sort'])$(id).disabled=!hasData;
        $('source').disabled=!hasData||S.busy;
        syncDraftSaveActions();
        syncTransferShortcut();
        const pending=items.filter(isUnprocessed).length;
        syncScoreControl();
        const scoredBefore=items.some(item=>!isUnprocessed(item))||lastScoredContext===contextKey();
        $('score-action-label').textContent=scoredBefore?'Chấm lại':'Chấm điểm';
        $('score-menu').classList.toggle('is-disabled',$('score-menu').inert);
        $('btn-process').disabled=S.busy||!S.cur;
        $('btn-process-pending').disabled=S.busy||!pending;
        $('btn-process-pending').textContent=pending?'Ảnh chưa xử lý ('+pending+')':'Ảnh chưa xử lý';
        $('btn-process-all').hidden=pending===items.length;
        const suggestions=items.filter(suggestionEligible);
        const suggestionsMenu=$('suggestions-menu');
        suggestionsMenu.hidden=!hasData;
        suggestionsMenu.inert=S.busy||!suggestions.length;
        suggestionsMenu.classList.toggle('is-disabled',suggestionsMenu.inert);
        suggestionsMenu.title=suggestions.length?'':'Chưa có ảnh đủ điều kiện áp dụng gợi ý của bộ chấm.';
        $('btn-suggestions').disabled=S.busy||!suggestions.some(item=>item.image_id===S.cur?.image_id)||Boolean(S.cur?.result?.decision.auto_blocked);
        $('btn-batch-suggestions').disabled=S.busy||!suggestions.some(item=>S.order.includes(item.image_id));
        $('btn-all-suggestions').disabled=S.busy||!suggestions.length;
        $('export-menu').inert=S.busy||!hasData;
        $('export-menu').classList.toggle('is-disabled',!hasData);
        const classes=activeClassReport();
        for(const button of document.querySelectorAll('[data-class-export]'))
            button.hidden=!classes||classes.status==='not_applicable';
        $('btn-next-review').hidden=!nextReviewImage(true);
        $('btn-next-review').disabled=S.busy;
    }
    function renderDatasetStats(n='—',c={},approved='—'){
        const stats=$('dataset-stats');stats.replaceChildren();
        for(const [number,label,short,tone] of [[n,'Tổng số ảnh','Ảnh'],[c.scored??'—','Ảnh có điểm','Điểm'],[approved,'Đã duyệt','Duyệt'],
            [c.Full??'—','Gợi ý Full','Full','full'],[c.Hybrid??'—','Gợi ý Hybrid','Hybrid','hybrid'],[c.Manual??'—','Gợi ý Manual','Manual','manual']]){
            const card=el('div',null,{class:'dataset-stat','data-tone':tone,'data-tip':label+' · '+number,tabindex:'0'});
            card.append(el('strong',number),el('span',label,{class:'stat-full'}),el('span',short,{class:'stat-short','aria-label':label}));
            stats.appendChild(card);
        }
    }
    function activeClassReport(){
        return source()==='annotation'?S.summary?.class_report:S.summary?.prelabel_class_report;
    }
    function renderDataset(){if(!S.summary)return;const src=source(),c=S.summary.counts[src],n=S.summary.n_images;
        const approved=S.summary.items.filter(i=>i.sources[src]?.draft_saved).length;
        $('counts').textContent='Đã xử lý '+c.processed+'/'+n+' ảnh · '+c.unscored+' ảnh đã xử lý chưa có điểm.';
        renderDatasetStats(n,c,approved);
        const baseline=src==='annotation'?S.summary.before_tool:S.summary.prelabel_before_tool;
        const effort=$('dataset-effort');effort.replaceChildren();
        effort.appendChild(el('strong',selectedMethod()==='vlm'?scorerName():'Trước khi lọc'));
        if(baseline?.score_kind===QWEN_QUALITY){
            effort.appendChild(el('p','Điểm Qwen trung bình · '+(baseline.quality_score==null?'—':value(baseline.quality_score)+'/100')+
                ' · '+baseline.n_scored_boxes+'/'+baseline.n_boxes_processed+' box gốc có điểm trong các ảnh chấm đủ.'));
        }else if(baseline?.score_kind==='vlm_verdict_v1'){
            effort.appendChild(el('p','Tỷ lệ giữ nguyên trong số đã đánh giá · '+(baseline.quality_score==null?'—':value(baseline.quality_score)+'%')+
                ' · '+baseline.n_scored_boxes+'/'+baseline.n_boxes_processed+' box có kết luận · '+baseline.n_uncertain+' chưa chắc · '+baseline.n_partial+' ảnh thiếu dữ liệu · '+baseline.n_errors+' lỗi.'));
        }
        const total=baseline?.metrics?.total_edit_units;
        effort.appendChild(el('p',total?.value==null?'Chưa đủ dữ liệu để tổng hợp công sửa.':
            '≈ '+value(total.value)+' thao tác gợi ý · '+total.measured_images+'/'+n+' ảnh có ước lượng'+(total.status==='partial'?' · tổng một phần, chưa phải toàn dataset.':'.')));
        effort.appendChild(el('small','Không phải số phút. Chưa chấm không được tính là 0; không suy ra công tiết kiệm sau khi loại box.'));
        const classSelect=$('class-filter'),chosenClass=classSelect.value;
        classSelect.replaceChildren(el('option','Tất cả lớp',{value:''}),...S.classes.map(c=>el('option',c,{value:c})));
        classSelect.value=chosenClass;
        const filter=$('filter').value,route=$('route-filter').value,cl=classSelect.value,hint=$('hint-filter').value,search=$('image-search').value.trim().toLowerCase();
        const nMissing=S.summary.items.filter(i=>logic.matchesSuggestion(i.sources[src],'__missing',cl)).length;
        $('hint-filter').querySelector('[value="__missing"]').textContent='Nghi thiếu ('+nMissing+' ảnh)';
        const items=logic.ordered(S.summary.items.filter(i=>{const r=i.sources[src];
            if(search&&!i.file_name.toLowerCase().includes(search))return false;
            if(!logic.matchesSuggestion(r,hint,cl))return false;
            if(route==='none'&&(!r||r.suggested_route))return false;
            if(route&&route!=='none'&&r?.suggested_route!==route)return false;
            if(filter==='__none')return !r;if(filter==='__reviewed')return !!r?.draft_saved;
            return filter!=='__pending'||Boolean(r&&!r.draft_saved);
        }),src,$('image-sort').value);
        S.order=items.map(i=>i.image_id);renderFrameTimeline(items);const host=$('image-list');host.replaceChildren();
        for(const it of items){
            const r=it.sources[src];
            const approved=hasApprovedDraft(it);
            const route=(r?.scored && r.suggested_route)?r.suggested_route:'neutral';
            const state=approved?'Approved':route;
            const b=el('button',null,{type:'button',class:'image-tile','data-active':String(S.cur?.image_id===it.image_id),'data-state':state});
            b.disabled=frameLoading;
            const img=el('img',null,{src:datasetImage(S.dsId,it.image_id,true,S.summary.dataset.inputs_revision),alt:'',loading:'lazy',decoding:'async',fetchpriority:'low'});
            const text=el('div');text.append(el('strong',it.file_name,{title:it.file_name}),el('small',approved?('✓ Đã duyệt'+(route!=='neutral'?' · '+route:'')):(r?(r.suggested_route || 'Chưa có tuyến'):'Chưa chấm')));
            if(r){const e=logic.effort(r);text.appendChild(el('small','Công sửa '+(e==null?'chưa có':'≈ '+value(e))+' · '+
                (ACE_EFFORT_LEVEL_VI[r.effort_label?.level] || 'Chưa xếp mức')));}
            if(r?.n_missing_candidates)text.appendChild(el('small','Nghi thiếu · '+r.n_missing_candidates+' vùng',{title:r.missing_classes.join(', ')}));
            b.dataset.imageId=it.image_id;
            b.append(img,text);b.addEventListener('click',()=>{setFrameListOpen(false);if(!S.busy)openImage(it.image_id).catch(report);});host.appendChild(b);}
        if(!items.length)host.appendChild(el('p','Không có ảnh trong bộ lọc này.',{class:'empty-state'}));
        const classReport=$('class-report');
        global.AutoCVATClassReport.render(classReport,activeClassReport(),
            {onExample:async ex=>{
                if(S.busy)return;
                $('studio-report-dialog').close();
                const opened=await openImage(ex.image_id);
                if(opened!==false&&ex.box_id){
                    if(S.cur?.result?.missing_candidates?.some(c=>c.candidate_id===ex.box_id))selectReviewSection('missing');
                    focusBox(ex.box_id,ex.xyxy);
                }
            },onError:report});
        const tableScroll=classReport.querySelector('table')?.parentElement;
        if(tableScroll){
            tableScroll.classList.add('class-report-table-scroll');
            tableScroll.tabIndex=0;
            tableScroll.setAttribute('role','region');
            tableScroll.setAttribute('aria-label','Bảng báo cáo theo lớp');
        }
        if(!classReport.childElementCount)classReport.append(el('p','Chưa có dữ liệu để lập báo cáo theo lớp.',{class:'note'}));
        syncReviewActions();renderTransferScope();}
    let frameTimer;
    let frameLoading=false;
    let failedFrameId=null;
    let frameIdle=Promise.resolve();
    let resolveFrameIdle;
    function setPlayButtonIcon(playing){
        const btn=$('frame-play');
        if(!btn)return;
        btn.innerHTML=window.acvIcon?window.acvIcon(playing?'pause':'play'):(playing?'❚❚':'▶');
        btn.setAttribute('aria-pressed',playing?'true':'false');
        btn.setAttribute('aria-label',playing?'Tạm dừng phát':'Phát ảnh');
    }
    function stopFramePlayback(){
        clearTimeout(frameTimer);
        frameTimer=null;
        setPlayButtonIcon(false);
    }
    let visibleReviewItems=[];
    function renderFrameTimeline(items){
        visibleReviewItems=items;
        const rail=$('frame-colors'), slider=$('frame-position');
        rail.replaceChildren(...items.map((item, idx)=>{
            const result=resultFor(item);
            const approved=hasApprovedDraft(item);
            const route=(result?.scored && result.suggested_route) ? result.suggested_route : 'neutral';
            const cls=approved ? 'Approved' : route;
            const lbl=approved ? (`Đã duyệt${route!=='neutral'?' ('+route+')':''}`) : (route==='neutral'?'Chưa chấm':route);
            return el('span',null,{class:cls,title:`#${idx+1} · ${item.file_name} · ${lbl}`});
        }));
        slider.max=Math.max(0,items.length-1);
        syncFrameSelection();
    }
    function syncFrameSelection(){
        const items=visibleReviewItems, slider=$('frame-position'), counter=$('frame-counter');
        const active=S.order.indexOf(S.cur?.image_id);
        slider.value=Math.max(0,active);
        if(counter)counter.textContent=items.length?`${active>=0?active+1:1} / ${items.length}`:'0 / 0';
        const activeItem=items[active];
        const route=activeItem&&resultFor(activeItem)?.scored&&resultFor(activeItem)?.suggested_route;
        slider.setAttribute('aria-valuetext',activeItem?activeItem.file_name+(route?' · '+route:''):'Chưa chọn khung ảnh');
        $('frame-name').textContent=S.cur?.item.image.file_name||'Tên khung ảnh';
        slider.disabled=frameLoading||items.length<2;
        $('frame-name').disabled=frameLoading||!items.length;
        const listToggle=$('btn-frame-list-toggle');
        if(listToggle)listToggle.disabled=frameLoading||!items.length;
        for(const id of ['frame-first','frame-back-five','btn-prev'])$(id).disabled=frameLoading||active<=0;
        for(const id of ['frame-last','frame-next-five','btn-next','frame-play'])$(id).disabled=frameLoading||!items.length||active>=items.length-1;
        $('image-list').querySelectorAll('.image-tile').forEach(button=>{button.disabled=frameLoading;});
    }
    async function seekFrame(index){
        const id=S.order[Math.max(0,Math.min(index,S.order.length-1))];
        if(!S.busy&&!frameLoading&&id&&id!==S.cur?.image_id)return openImage(id);
    }
    function setFrameLoading(loading){
        frameLoading=loading;
        if(loading)frameIdle=new Promise(resolve=>{resolveFrameIdle=resolve;});
        else resolveFrameIdle?.();
        $('frame-name').setAttribute('aria-busy',String(loading));
        $('canvas-wrap').setAttribute('aria-busy',String(loading));
        $('sec-image').toggleAttribute('data-frame-loading',loading);
        for(const id of ['canvas','review-section-scroll','review-save'])$(id).inert=loading;
        document.querySelector('.viewer-toolbar').inert=loading;
        document.querySelector('.review-sections').inert=loading;
        $('scoring-config-menu').inert=loading;
        syncFrameSelection();
        syncScoreControl();
        $('score-menu').classList.toggle('is-disabled',$('score-menu').inert);
    }
    function frameImageNotice(text,retryId=null){
        failedFrameId=retryId;
        $('frame-image-notice').hidden=!text;
        $('frame-image-status').textContent=text;
        $('frame-image-retry').hidden=!retryId;
    }
    for(const [id,delta] of [['frame-first',-Infinity],['frame-back-five',-5],['btn-prev',-1],['btn-next',1],['frame-next-five',5],['frame-last',Infinity]]){
        $(id).onclick=()=>{stopFramePlayback();seekFrame(S.order.indexOf(S.cur?.image_id)+delta).catch(report);};
    }
    const frameShortcut={KeyD:-1,KeyF:1,KeyC:-5,KeyV:5,ArrowLeft:-1,ArrowRight:1};
    document.addEventListener('keydown',event=>{
        const delta=frameShortcut[event.code];
        if(delta==null||event.repeat||event.defaultPrevented||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||
            event.target.closest?.('input,select,textarea,[contenteditable],summary'))return;
        if($('suggestions-dialog').open&&!$('suggestion-frame-list').hidden)return;
        if($('suggestions-dialog').open){
            event.preventDefault();seekSuggestion(delta);return;
        }
        if(S.step!=='review'||!S.cur||S.busy||document.querySelector('dialog[open]')||
            event.target.closest?.('button'))return;
        event.preventDefault();
        stopFramePlayback();
        seekFrame(S.order.indexOf(S.cur.image_id)+delta).catch(report);
    });
    $('frame-position').onchange=event=>{
        stopFramePlayback();
        seekFrame(Number(event.target.value)).finally(()=>{
            event.target.value=Math.max(0,S.order.indexOf(S.cur?.image_id));
        }).catch(report);
    };
    function setFrameListOpen(open){
        const pop=$('image-list-popover');
        pop.hidden=!open;
        for(const id of ['frame-name','btn-frame-list-toggle'])$(id).setAttribute('aria-expanded',String(open));
        if(open){
            const act=pop.querySelector('.image-tile[data-active="true"]');
            if(act&&typeof act.scrollIntoView==='function')act.scrollIntoView({block:'nearest',inline:'center'});
        }
    }
    let frameListTrigger;
    for(const id of ['frame-name','btn-frame-list-toggle'])
        $(id).onclick=event=>{frameListTrigger=event.currentTarget;setFrameListOpen($('image-list-popover').hidden);};
    document.addEventListener('click',event=>{
        const pop=$('image-list-popover');
        if(pop.hidden||pop.contains(event.target)||event.target.closest('.frame-name-combo'))return;
        setFrameListOpen(false);
    });
    document.addEventListener('keydown',event=>{
        if(event.key==='Escape'&&!$('image-list-popover').hidden){
            setFrameListOpen(false);
            frameListTrigger?.focus();
        }
    });
    $('frame-play').onclick=()=>{
        if(frameTimer){stopFramePlayback();return;}
        setPlayButtonIcon(true);
        const tick=async()=>{
            if(S.step!=='review'||S.busy||S.cur?.draft?.dirty){stopFramePlayback();return;}
            const index=S.order.indexOf(S.cur?.image_id)+1;
            if(index>=S.order.length){stopFramePlayback();return;}
            try{await seekFrame(index);}
            catch(error){stopFramePlayback();report(error);return;}
            if(frameTimer)frameTimer=setTimeout(tick,850);
        };
        frameTimer=setTimeout(tick,0);
    };
    renderFrameTimeline([]);
    function resetReviewHistory(){
        $('scoring-history').open=false;
        $('scoring-history-list').replaceChildren();
    }
    $('scoring-history').ontoggle=async()=>{
        const panel=$('scoring-history'), host=$('scoring-history-list'), id=S.dsId;
        if(!panel.open)return;
        host.textContent=id?'Đang tải lịch sử…':'Chưa chọn bộ dữ liệu.';
        if(!id)return;
        try{
            const {rows}=await api(queueUrl+'/history/'+encodeURIComponent(id));
            if(id!==S.dsId||!panel.open)return;
            if(!rows.length){host.textContent='Chưa có lượt chấm hoàn tất.';return;}
            host.replaceChildren(...rows.map(row=>{
                const date=new Date(row.finished_at*1000).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'});
                const entry=el('div',null,{class:'history-entry'});
                entry.append(el('strong',row.quality_score==null?row.scored+'/'+row.total+' ảnh có điểm':(row.scoring_method==='vlm'&&row.score_kind!==QWEN_QUALITY?'Tỷ lệ giữ lại ':'Điểm TB ')+value(row.quality_score)+'/100'),
                    el('small',date+' · '+value(row.elapsed_ms)+' ms'),
                    el('small',window.acvScoringQueue.label(row.status)+' · '+row.model));
                return entry;
            }));
        }catch(error){if(id===S.dsId&&panel.open)host.textContent=error.message;}
    };
    async function openImage(id,force=false,resumeDraft=null,onPixels){
        if(frameLoading)return false;
        const lastFocus=document.activeElement;
        const focusPreview=lastFocus?.closest('#canvas');
        setFrameLoading(true);
        let target=null;
        try{
            if(!force&&!(await dirtyAllowed()))return false;
            const key=contextKey(),storageKey=reviewStorageKey,epoch=++S.pageEpoch;
            const url=datasetImage(S.dsId,id);
            const original=fetchPreviewOriginal(url);
            frameImageNotice('Đang mở ảnh…');
            const cached=prefetchedReviewItems.get(id);
            let item;
            if(!force&&cached?.context===key&&performance.now()-cached.started<15000)item=await cached.request;
            item ||= await api(reviewItemUrl(id),{signal:AbortSignal.timeout(20000)});
            if(key!==contextKey()||epoch!==S.pageEpoch)return false;
            S.cur?.viewport?.destroy();
            if(activePreviewUrl){URL.revokeObjectURL(activePreviewUrl);activePreviewUrl=null;}
            const result=matchingResult(item);
            S.cur={image_id:id,item,result,draft:result?logic.draftFromServer(result):null,active:null,view:null,viewport:null,reviewStorageKey:storageKey,
                reviewSection:viewMode()==='original'?'original':'draft',reviewScroll:{},seenMissing:new Set()};
            if($('hint-filter').value==='__missing'&&result?.missing_candidates?.length){
                S.cur.reviewSection='missing';
                document.querySelector('input[name="view"][value="draft"]').checked=true;
            }
            if(resumeDraft?.source===source()&&result?.result_id===resumeDraft.result_id&&
                (result?.draft?.draft_digest||null)===resumeDraft.expected_draft_digest){
                S.cur.draft=logic.draftFromServer({...result,draft:{...resumeDraft,saved:false}});
                S.cur.draft.dirty=true;
            }else if(resumeDraft){
                message('Kết quả chấm hoặc bản nháp đã thay đổi. Studio đã mở bản hiện tại.',true);
            }
            $('sec-image').hidden=false;$('img-title').textContent=item.image.file_name;
            syncFrameSelection();
            const host=$('image-list');
            host.querySelector('[data-active="true"]')?.setAttribute('data-active','false');
            host.querySelector('[data-image-id="'+CSS.escape(id)+'"]')?.setAttribute('data-active','true');
            renderImage();$('review-section-scroll').scrollTop=0;$('viewer-recommendation-scroll').scrollTop=0;syncReviewActions();rememberReview();
            target=S.cur;
            onPixels?.();
            await showPreviewPixels(original,url,()=>S.cur===target,(imageUrl,final)=>{
                if(imageUrl)target.pixelUrl=imageUrl;
                if(final&&imageUrl)activePreviewUrl=imageUrl;
                for(const {svg} of target.previewPanels) {
                    if(imageUrl)svg.firstElementChild.setAttribute('href',imageUrl);
                }
                if(!final)frameImageNotice('Đang tải ảnh gốc…');
            });
            if(S.cur!==target)return false;
            frameImageNotice(activePreviewUrl?'':'Không tải được ảnh gốc.',activePreviewUrl?null:id);
            if(epoch===S.pageEpoch&&key===contextKey()&&!scoringJob&&!submittingScore){
                const offset=S.order.indexOf(id);
                if(offset>=0){
                    const next=S.order[offset+1],previous=S.order[offset-1];
                    prefetchReviewItem(next,key);
                    prefetchReviewItem(previous,key);
                    if(next&&!navigator.connection?.saveData)
                        void fetchPreviewOriginal(datasetImage(S.dsId,next),'low');
                }
            }
            return true;
        }catch(error){
            frameImageNotice('Không mở được ảnh.',id);
            throw error;
        }finally{
            setFrameLoading(false);
            if(focusPreview&&document.activeElement===document.body)
                $('canvas').querySelector('svg')?.focus({preventScroll:true});
        }
    }
    $('frame-image-retry').onclick=()=>{
        if(failedFrameId&&!frameLoading){
            const cur=S.cur;
            const sameImage=cur?.image_id===failedFrameId;
            const draft=sameImage&&cur.draft?.dirty?logic.draftBody(cur.result,cur.draft,source()):null;
            void openImage(failedFrameId,sameImage,draft).catch(report);
        }
    };
    const prefetchedReviewItems=new Map();
    const itemPath=id=>'/m31/ace/ds/'+S.dsId+'/item/'+encodeURIComponent(id);
    const reviewItemUrl=(id,choice=scoringChoice)=>itemPath(id)+'?'+summaryQuery(choice);
    function prefetchReviewItem(id,context){
        if(!id)return;
        const existing=prefetchedReviewItems.get(id);
        if(existing?.context===context&&performance.now()-existing.started<10000)return;
        prefetchedReviewItems.delete(id);
        const request=api(reviewItemUrl(id),{priority:'low',signal:AbortSignal.timeout(15000)}).catch(()=>null);
        prefetchedReviewItems.set(id,{context,request,started:performance.now()});
        if(prefetchedReviewItems.size>2)prefetchedReviewItems.delete(prefetchedReviewItems.keys().next().value);
    }
    function matchingResult(item){
        const result=item.results[source()];
        return result?.scoring_method===selectedMethod()&&
            (source()!=='detector'||result.prelabel_pipeline===pipeline())?result:null;
    }
    const previewOriginals=new Map();
    function fetchPreviewOriginal(url,priority='high'){
        const existing=previewOriginals.get(url);
        if(existing){
            previewOriginals.delete(url);previewOriginals.set(url,existing);
            return existing;
        }
        const request=fetch(url,{priority,signal:AbortSignal.timeout(20000)}).then(response=>response.ok?response.blob():null).catch(()=>null);
        previewOriginals.set(url,request);
        if(previewOriginals.size>6)previewOriginals.delete(previewOriginals.keys().next().value);
        request.then(blob=>{
            if((!blob||blob.size>8*1024*1024)&&previewOriginals.get(url)===request)previewOriginals.delete(url);
        });
        return request;
    }
    async function showPreviewPixels(original,url,isCurrent,paint){
        let settled=false;
        const thumbnail=url+(url.includes('?')?'&':'?')+'preview=true';
        const decode=async(src,priority)=>{
            const image=new Image();
            image.fetchPriority=priority;
            image.src=src;
            await image.decode();
        };
        const timer=setTimeout(async()=>{
            try{
                await decode(thumbnail,'high');
                if(!settled&&isCurrent())paint(thumbnail,false);
            }catch{}
        },150);
        let objectUrl;
        try{
            const blob=await original;
            if(blob&&isCurrent()){
                objectUrl=URL.createObjectURL(blob);
                await decode(objectUrl,'high');
            }
        }catch{
            if(objectUrl)URL.revokeObjectURL(objectUrl);
            objectUrl=null;
        }finally{
            settled=true;
            clearTimeout(timer);
        }
        if(isCurrent())paint(objectUrl,true);
        else if(objectUrl)URL.revokeObjectURL(objectUrl);
        return Boolean(objectUrl);
    }
    function renderVlmUsage(r){
        const host=$('vlm-usage'),meta=r?.assessment?.vlm,compute=r?.compute||{};
        host.replaceChildren();
        host.hidden=r?.scoring_method!=='vlm'||!meta;
        if(host.hidden)return;
        const count=(...names)=>names.reduce((n,name)=>n+(meta.counts?.[name]||0),0);
        const failed=r.stages?.scoring?.status==='failed';
        const rows=[['Box gốc',r.decision.image.n_boxes]];
        if(!failed)rows.push(['Giữ nguyên',count('KEEP')],['Sai lớp',count('RELABEL','BOTH')],['Sai vị trí',count('RESIZE','BOTH')],
            ['Nghi thừa',count('DELETE')],['Chưa chắc chắn',count('UNCERTAIN')],['Nghi thiếu',(r.missing_candidates||[]).length]);
        if(compute.elapsed_ms!=null)rows.push(['Thời gian xử lý',value(compute.elapsed_ms/1000)+' giây']);
        const cloud=r.vlm_profile in CLOUD_SCORERS;
        if(compute.prompt_tokens!=null)rows.push(['Token đầu vào',value(compute.prompt_tokens)],['Token đầu ra',value(compute.completion_tokens||0)],
            ['Tổng token',value(compute.prompt_tokens+(compute.completion_tokens||0))]);
        if(compute.reasoning_tokens)rows.push(['Trong đó suy luận',value(compute.reasoning_tokens)]);
        if(cloud&&compute.provider)rows.push(['Nơi xử lý ảnh',compute.provider]);
        if(cloud&&compute.cost_usd!=null)rows.push(['Chi phí OpenRouter báo',usd(compute.cost_usd)]);
        if(cloud&&compute.estimated_cost_usd!=null)rows.push(['Chi phí ước tính',usd(compute.estimated_cost_usd)]);
        for(const [name,amount] of rows)host.append(el('dt',name),el('dd',amount));
        if(!cloud)return;
        const note=compute.cost_unknown?'Chưa rõ chi phí của lần gọi này. Cần đối soát trước khi chấm tiếp.':
            compute.cache_hit?'Đọc từ kết quả đã lưu. Không gọi API, không thêm chi phí.':
            compute.cost_usd!=null?'Số OpenRouter báo là credit đã trừ. Số ước tính lấy từ token và đơn giá trong cấu hình.':
            compute.estimated_cost_usd!=null?'Tính từ số token và đơn giá trong cấu hình. Không phải số tiền đã trừ.':'';
        if(note)host.append(el('p',note,{class:'note'}));
    }
    function renderCards(r){const host=$('scorecards');host.replaceChildren();if(!r)return;
        const d=r.decision,v=d.estimates.values || {},states=d.estimates.component_status || {},scored=aceIsScored(r)&&!d.auto_blocked;
        const fields=[['Công sửa dự kiến',v.total_edit_units,'thao tác, chưa phải phút','total_edit_units'],
            ['Điểm box trung bình',d.image.quality_score,d.scorer?.score_kind==='reference_agreement'?'mức đồng thuận, không phải accuracy':'ước lượng CLC, chưa phải accuracy','quality'],
            ['Xóa / nghi thừa',v.delete_boxes,'box','delete_boxes'],['Đổi lớp',v.relabel_operations,'lần','relabel_operations'],
            ['Chỉnh vị trí',v.resize_operations,'box','resize_operations'],['Thêm / nghi thiếu',v.add_boxes,'box','add_boxes']];
        if(r.scoring_method==='vlm')fields[1]=[r.scorer?.score_kind===QWEN_QUALITY?'Điểm Qwen trung bình':'Tỷ lệ giữ nguyên',d.image.quality_score,d.image.n_scored+'/'+d.image.n_boxes+' box đã đánh giá','quality'];
        for(const [label,val,unit,k] of fields){const available=scored&&val!=null&&!(states[k]==='unavailable');
            const amount=available?(k==='quality'?'':'≈ ')+value(val)+(k==='quality'?'/100':''):'—';
            const detail=available?unit:'Chưa có ước lượng';
            const card=el('div',null,{class:'score-card','data-metric':k,'data-tip':label+' · '+amount+' · '+detail,tabindex:'0'});
            card.append(el('span',label),el('strong',amount),el('small',detail));
            host.appendChild(card);
        }
    }
    function renderImage(){const cur=S.cur;if(!cur)return;const r=cur.result;
        renderVlmUsage(r);
        $('image-position').textContent='Ảnh '+(S.order.indexOf(cur.image_id)+1)+' / '+S.order.length+' · '+cur.item.image.width+' × '+cur.item.image.height;
        $('review-frame-panel').hidden=false;
        $('outcome').dataset.outcome=r?.outcome || '';$('outcome').textContent=r?
            (r.scoring_method==='vlm'?(r.assessment?.vlm?.label?'':vlmName(r.vlm_profile)+' · ')+r.stages.scoring.message:(METHODS[r.scoring_method] || 'Đánh giá')+' · '+aceOutcomeText(r)):'Chưa xử lý ảnh này. Mở Chấm điểm và chọn Ảnh đang mở.';
        $('review-save').hidden=false;
        $('draft-status').hidden=!r;
        if(!r)$('draft-save-feedback').hidden=true;
        $('viewer-recommendation').hidden=!r;
        syncDraftSaveActions();
        if(r){const d=r.decision,dr=cur.draft;$('badge').dataset.route=d.route || 'none';$('badge').textContent=aceRouteBadge(d).replace('Đề xuất:','Gợi ý ban đầu:');
            const geometryKeys=new Set(d.boxes.map(b=>JSON.stringify([b.class_name,b.xyxy]))),duplicates=d.boxes.length-geometryKeys.size;
            $('why').textContent=r.scoring_method==='vlm'?d.recommendation.why:aceRouteWhy(d);$('warning').textContent=(duplicates?
                'Nhãn gốc có '+duplicates+' box trùng lớp và tọa độ, chồng khít nên khó thấy trên ảnh. ':'')+
                'Báo cáo điểm và công sửa thuộc nhãn gốc trước khi sửa/lọc; model có thể sai hoặc bỏ sót.';
            renderCards(r);
            const effortOptions={effortLabel:d.effort_label,available:aceIsScored(r)&&!d.auto_blocked,empty:!d.boxes.length};
            for(const id of ['image-effort-level','report-image-effort']){
                $(id).replaceChildren();appendEffortLabel($(id),effortOptions);
            }
            const compactEffort=$('image-effort-level').firstElementChild;
            compactEffort.dataset.tip=compactEffort.querySelector('.note').textContent;
            compactEffort.tabIndex=0;
            compactEffort.querySelector('strong').removeAttribute('title');
            $('report-image-name').textContent=cur.item.image.file_name;
            $('metrics').textContent=logic.metricsText(r);
            const countsText=logic.countsText(r,dr);
            const hybrid=dr.route==='Hybrid'?dr:logic.setRoute(d,{...dr},'Hybrid');
            const routeCounts={Full:d.draft.Full.length,
                Hybrid:logic.sentIds(d,hybrid).size+logic.candidateIds(r,hybrid).length,Manual:0};
            for(const n of document.querySelectorAll('#route-cards [data-route]')){
                const route=n.dataset.route,selected=dr.route===route;
                n.disabled=!d.allowed_routes[route];
                n.querySelector('.review-count').textContent=n.disabled?'—':routeCounts[route];
                n.setAttribute('aria-label',route+(n.disabled?' · Không khả dụng':' · '+routeCounts[route]+' box sẽ gửi'));
                n.dataset.selected=String(selected);
                n.setAttribute('aria-pressed',String(selected));
                if(selected)n.dataset.tip=countsText;
                else delete n.dataset.tip;
            }
            $('route').value=dr.route || '';$('manual-note').hidden=dr.route!=='Manual';
            const pending=logic.pendingRepairs(r,dr).length;
            $('notice').textContent=pending?pending+' box cần duyệt gợi ý sửa trước khi lưu.':dr.notice || '';
            $('draft-status').textContent=dr.dirty?'Bản nháp có thay đổi, chưa duyệt.':dr.saved?'✓ Đã duyệt và lưu. Chưa gửi CVAT.':'Kiểm tra rồi bấm Lưu bản nháp.';
            renderSaveFeedback();
            const stages=r.stages||{};
            $('stages').replaceChildren(...Object.entries(ACE_STAGE_VI).filter(([key])=>stages[key]).map(([key,label])=>{
                const stage=stages[key],row=el('li');
                const heading=el('div',null,{class:'report-stage-heading'});
                heading.append(el('strong',label),el('span',ACE_STATUS_VI[stage.status]||stage.status,{class:'report-stage-status','data-status':stage.status}));
                row.append(heading,el('p',stage.message));
                if(stage.fix)row.append(el('p','Cách khắc phục: '+stage.fix,{class:'report-stage-fix'}));
                return row;
            }));
            $('policy-label').textContent=d.policy.label;
            $('reasons').replaceChildren(...d.reasons.map(x=>el('li',x.text)));
            $('reasons').hidden=!d.reasons.length;
            const eff=aceEffortLines(d.estimates);$('effort').replaceChildren(...eff.lines.map(l=>el('li',l)));$('tech-effort').textContent=eff.detail;
        }
        renderReviewSection();renderOverlay();syncTransferShortcut();}
    function syncReviewSectionCounts(){
        const cur=S.cur,r=cur.result,dr=cur.draft;
        const originals=source()==='annotation'||!r?cur.item.annotation_original?.boxes:r.prediction;
        const missing=r?.missing_candidates||[];
        const chosen=missing.filter(c=>dr?.addedIds.has(c.candidate_id)).length;
        const unseen=missing.filter(c=>!cur.seenMissing.has(c.candidate_id)&&!dr?.addedIds.has(c.candidate_id)).length;
        const pending=r?logic.pendingRepairs(r,dr).length:0;
        const boxCount=r?.decision.boxes.length||0;
        const counts={
            draft:[boxCount,dr?.saved?'done':pending?'pending':r?'ready':'empty',dr?.saved?'Đã duyệt và lưu':pending+' box cần xử lý gợi ý sửa'],
            missing:[chosen?chosen+'/'+missing.length:missing.length,missing.length?(unseen?'pending':'done'):'empty',
                chosen+' vùng đã chọn thêm · '+unseen+' vùng chưa xem'],
            original:[originals?.length||0,originals?.length?'ready':'empty','Số box nhãn gốc'],
        };
        for(const button of document.querySelectorAll('[data-review-section]')){
            const kind=button.dataset.reviewSection,[count,state,label]=counts[kind],badge=button.querySelector('.review-count');
            button.setAttribute('aria-pressed',String(cur.reviewSection===kind));
            button.disabled=kind!=='original'&&!r;
            badge.textContent=(state==='done'?'✓ ':'')+count;
            badge.dataset.state=state;
            badge.title=label;
        }
    }
    function renderReviewSection(){
        const cur=S.cur,r=cur.result,section=cur.reviewSection;
        document.querySelector('.review-sections').hidden=!r&&!cur.item.annotation_original?.boxes?.length;
        $('sec-draft').hidden=!r||section!=='draft';
        $('missing-candidates').hidden=!r||section!=='missing';
        $('review-original').hidden=section!=='original';
        $('review-section-scroll').hidden=$('sec-draft').hidden&&$('missing-candidates').hidden&&$('review-original').hidden;
        if(!$('sec-draft').hidden)renderBoxes();
        if(!$('missing-candidates').hidden)renderMissing();
        if(section==='original'){
            const host=$('review-original');
            const labels=logic.overlayItems(cur.item,source(),'original',r,cur.draft);
            const assessed=new Map((r?.decision.boxes||[]).map(box=>[box.box_id,box]));
            const canFocus=box=>previewRegionValid(box.xyxy,cur.item.image.width,cur.item.image.height);
            host.replaceChildren(...labels.map((box,index)=>{
                const judged=assessed.get(box.box_id);
                const invalid=!canFocus(box);
                const verdict=invalid?'Tọa độ không hợp lệ':box.kind==='bad'?'Cần kiểm tra nhãn':judged?.verdict||aceVerdict(judged,r?.decision.auto_blocked);
                const state=invalid||box.kind==='bad'?'review':boxTone(judged,verdict);
                const button=el('button',null,{
                    type:'button',class:'review-original-box','data-review-box-id':box.box_id,'data-tip':box.title,
                    'aria-pressed':String(box.box_id===cur.active),
                    onclick:()=>focusBox(box.box_id,box.xyxy),
                });
                button.disabled=invalid;
                const head=boxCardHeading(index,box.label,logic.boxScoreLabel(judged),state);
                const note=el('span',verdict||'Chưa có điểm',{class:'box-reason'});
                button.append(head,note);
                if(!invalid){
                    const icon=el('span',null,{class:'box-preview-icon','aria-hidden':'true'});
                    icon.innerHTML=window.acvIcon('eye');
                    button.append(icon);
                }
                return button;
            }));
            if(!labels.length)host.append(el('p','Ảnh này chưa có nhãn gốc.',{class:'note'}));
        }
        syncReviewSectionCounts();
    }
    function selectReviewSection(section){
        const cur=S.cur,scroll=$('review-section-scroll');
        if(!cur)return;
        const changed=cur.reviewSection!==section;
        if(changed){
            cur.reviewScroll[cur.reviewSection]=scroll.scrollTop;
            cur.active=null;cur.view=null;cur.reviewSection=section;
        }
        document.querySelector('input[name="view"][value="'+(section==='original'?'original':'draft')+'"]').checked=true;
        renderReviewSection();
        if(changed)scroll.scrollTop=cur.reviewScroll[section]||0;
        renderOverlay();
    }
    function renderSaveFeedback(){const cur=S.cur,dr=cur?.draft;if(!dr)return;
        const issue=cur.saveIssue,host=$('draft-save-feedback');host.hidden=!issue;
        $('draft-save-error').textContent=issue?.message || '';
        $('btn-review-pending').hidden=issue?.kind!=='repairs';
    }
    function viewMode(){return document.querySelector('input[name="view"]:checked').value;}
    let activePreviewUrl;
    function mainPreviewPanels(host,cur,split){
        if(cur.previewPanels?.length===(split?2:1))return cur.previewPanels;
        const {image:im}=cur.item,ns='http://www.w3.org/2000/svg';
        cur.previewPanels=(split?['Bản nháp','Nhãn gốc']:['']).map(name=>{
            const panel=el('div',null,{class:'canvas-panel'}),svg=document.createElementNS(ns,'svg');
            svg.style.setProperty('--image-ratio',im.width/im.height);
            const image=document.createElementNS(ns,'image');
            if(cur.pixelUrl)image.setAttribute('href',cur.pixelUrl);
            image.setAttribute('width',im.width);image.setAttribute('height',im.height);
            svg.append(image);
            panel.append(svg);
            if(name)panel.append(el('span',name,{class:'canvas-panel-name'}));
            return {panel,svg,name};
        });
        host.classList.toggle('is-split',split);
        host.replaceChildren(...cur.previewPanels.map(entry=>entry.panel));
        return cur.previewPanels;
    }
    function appendPreviewCaption(svg,rect,caption,color,show){
        const text=document.createElementNS(svg.namespaceURI,'text');
        text.textContent=caption;
        for(const [key,value] of Object.entries({class:'preview-caption',fill:color,'data-preview-label':'true',
            'data-preview-x':rect.x.baseVal.value,'data-preview-y':rect.y.baseVal.value,
            'data-preview-right':rect.x.baseVal.value+rect.width.baseVal.value,
            'data-preview-bottom':rect.y.baseVal.value+rect.height.baseVal.value,
            'data-show-caption':String(show)}))text.setAttribute(key,value);
        svg.append(text);
    }
    function linkedPreviewViewports(panels,{width,height,initial,onChange}){
        let syncing=false;
        const ports=[];
        for(const [index,svg] of panels.entries()){
            ports.push(previewViewport(svg,{width,height,initial,panButton:2,onChange:(view,percent)=>{
                for(const label of svg.querySelectorAll('[data-preview-label]')){
                    const box=label.dataset;
                    label.toggleAttribute('data-offscreen',+box.previewRight<=view[0]||+box.previewBottom<=view[1]||
                        +box.previewX>=view[0]+view[2]||+box.previewY>=view[1]+view[3]);
                }
                if(syncing)return;
                onChange(view,percent);
                syncing=true;
                ports[1-index]?.setView(view);
                syncing=false;
            }}));
            if(svg.dataset.viewName)
                svg.setAttribute('aria-label',svg.dataset.viewName+' · '+svg.getAttribute('aria-label'));
        }
        return {zoom:factor=>ports[0].zoom(factor),reset:()=>ports[0].reset(),destroy:()=>ports.forEach(port=>port.destroy())};
    }
    function renderOverlayItems(svg,cur,mode){
        const im=cur.item.image,ns=svg.namespaceURI;
        while(svg.lastChild!==svg.firstChild)svg.lastChild.remove();
        const fallback={route:'Manual',selected:new Set(),edits:{}};
        const showMissing=cur.reviewSection==='missing';
        const items=logic.overlayItems(cur.item,source(),mode,cur.result,cur.draft || fallback);
        const candidates=cur.result?.missing_candidates || [];
        for(const c of candidates)if(mode==='draft'&&(showMissing||cur.active===c.candidate_id || cur.draft?.addedIds.has(c.candidate_id)))
            items.push({box_id:c.candidate_id,xyxy:c.xyxy,kind:'missing',tag:c.class_name+(cur.draft?.addedIds.has(c.candidate_id)?' · Đã chọn thêm':' · nghi thiếu'),title:'Vùng model gợi ý, cần bạn kiểm tra.'});
        const sent=cur.result&&cur.draft?logic.sentIds(cur.result.decision,cur.draft):new Set();
        const baseline=mode==='draft'&&cur.draft?.dirty?logic.draftFromServer(cur.result):null;
        const previousSent=baseline?logic.sentIds(cur.result.decision,baseline):null;
        const previousAdded=new Set(baseline?logic.candidateIds(cur.result,baseline):[]);
        const pendingBoxes=new Set(baseline?items.filter(({box_id:id,kind})=>kind==='missing'
            ? previousAdded.has(id)!==cur.draft.addedIds.has(id)
            : previousSent.has(id)!==sent.has(id) ||
                baseline.reviewedOriginal.has(id)!==cur.draft.reviewedOriginal.has(id) ||
                JSON.stringify(baseline.edits[id])!==JSON.stringify(cur.draft.edits[id])
        ).map(item=>item.box_id):[]);
        const colors={send:'#4fc28f',review:'#ffc358',exclude:'#f1827b',raw:'#76b3f6',bad:'#c094ff',missing:'#c5a3ff'};
        for(const item of items){if(!previewRegionValid(item.xyxy,im.width,im.height))continue;
            if(!(showMissing&&item.kind==='missing')&&mode==='draft'&&!$('show-excluded').checked&&cur.active!==item.box_id&&
                !sent.has(item.box_id)&&!cur.draft?.addedIds.has(item.box_id)&&!cur.draft?.showOriginal)continue;
            if($('focus-only').checked&&cur.active&&cur.active!==item.box_id)continue;
            const [x,y,x2,y2]=item.xyxy,rect=document.createElementNS(ns,'rect');
            for(const [k,v] of Object.entries({x,y,width:x2-x,height:y2-y,fill:'transparent',stroke:colors[item.kind] || colors.raw,
                'stroke-width':cur.active===item.box_id?3:1.8,'data-box-id':item.box_id,'data-kind':item.kind,'stroke-dasharray':['review','missing'].includes(item.kind)?'5 3':'none'}))rect.setAttribute(k,v);
            if(pendingBoxes.has(item.box_id)){
                const outline=rect.cloneNode();
                outline.removeAttribute('data-box-id');outline.removeAttribute('data-kind');
                outline.setAttribute('class','preview-unsaved-box');
                svg.appendChild(outline);
            }
            const title=document.createElementNS(ns,'title');
            title.textContent=pendingBoxes.has(item.box_id)?item.title+' · Thay đổi chưa lưu':item.title;
            rect.appendChild(title);
            rect.addEventListener('click',()=>{
                const section=item.kind==='missing'?'missing':mode==='original'?'original':'draft';
                const id=CSS.escape(item.box_id);
                const selector=section==='missing'?'[data-candidate-id="'+id+'"]':
                    section==='original'?'[data-review-box-id="'+id+'"]':'#sec-draft [data-box-id="'+id+'"]';
                if(cur.reviewSection!==section)selectReviewSection(section);
                if(section==='draft'&&!document.querySelector(selector)){
                    $('box-filter').value='';
                    cur.lastBoxChoice=null;
                    renderBoxes();
                }
                focusBox(item.box_id,item.xyxy);
                document.querySelector(selector)?.scrollIntoView({block:'nearest'});
            });svg.appendChild(rect);
            appendPreviewCaption(svg,rect,item.tag,colors[item.kind]||colors.raw,$('show-labels').checked||cur.active===item.box_id);
        }
        return pendingBoxes.size;
    }
    function renderOverlay(){
        const cur=S.cur,host=$('canvas');
        $('clear-focus').disabled=!cur?.active;
        cur?.viewport?.destroy();
        if(!cur){
            host.replaceChildren();
            if(activePreviewUrl){URL.revokeObjectURL(activePreviewUrl);activePreviewUrl=null;}
            return;
        }
        const split=$('viewer-split').getAttribute('aria-pressed')==='true';
        const mode=cur.result?viewMode():'original';
        const panels=mainPreviewPanels(host,cur,split);
        let pending=0;
        for(const [index,{svg,name}] of panels.entries()){
            pending+=renderOverlayItems(svg,cur,split?(index===0?'draft':'original'):mode);
            if(name)svg.dataset.viewName=name;
        }
        $('legend-unsaved').hidden=!pending;
        const sent=cur.result&&cur.draft?logic.sentIds(cur.result.decision,cur.draft).size+logic.candidateIds(cur.result,cur.draft).length:0;
        $('preview-caption').textContent=!split&&viewMode()==='original'?'Nhãn gốc · chưa bị thay đổi':
            'Bản nháp · '+sent+' box sẽ gửi'+(cur.draft?.dirty?' · chưa lưu':'');
        cur.viewport=linkedPreviewViewports(panels.map(({svg})=>svg),{...cur.item.image,initial:cur.view,onChange:(view,percent)=>{
            cur.view=view;$('zoom-label').textContent=percent+'%';
        }});
        document.querySelector('#sec-draft .brow[data-active="true"]')?.setAttribute('data-active','false');
        document.querySelector('#missing-candidates .brow[data-active="true"]')?.setAttribute('data-active','false');
        document.querySelector('#review-original .review-original-box[aria-pressed="true"]')?.setAttribute('aria-pressed','false');
        if(cur.active){
            const active=CSS.escape(cur.active);
            document.querySelector('#sec-draft .brow[data-box-id="'+active+'"]')?.setAttribute('data-active','true');
            document.querySelector('#missing-candidates [data-candidate-id="'+active+'"]')?.setAttribute('data-active','true');
            document.querySelector('#review-original [data-review-box-id="'+active+'"]')?.setAttribute('aria-pressed','true');
        }
    }
    function focusBox(id,xyxy){const cur=S.cur;if(!cur)return;
        if(!cur.active)cur.preFocusView=cur.view;
        cur.active=id;
        if(cur.reviewSection==='missing'&&cur.result?.missing_candidates?.some(candidate=>candidate.candidate_id===id)){
            cur.seenMissing.add(id);syncReviewSectionCounts();
        }
        const b=cur.result?.decision.boxes.find(b=>b.box_id===id) || cur.item.annotation_original?.boxes.find(b=>b.box_id===id);
        const region=xyxy || b?.xyxy;if(previewRegionValid(region,cur.item.image.width,cur.item.image.height))
            cur.view=previewBoxView(region,cur.item.image.width,cur.item.image.height);
        renderOverlay();}
    function selectBox(b,keep){if(S.busy)return;const {decision:d}=S.cur.result,dr=S.cur.draft;
        if(!d.allowed_routes.Hybrid&&!(keep&&dr.route==='Full'))return;
        if(dr.route==='Full'&&!keep){dr.route='Hybrid';dr.selected=new Set(d.draft.Full);}
        else if(dr.route!=='Full'&&dr.route!=='Hybrid'){dr.route='Hybrid';dr.selected=new Set();}
        if(dr.route==='Hybrid'){if(keep)dr.selected.add(b.box_id);else{dr.selected.delete(b.box_id);delete dr.edits[b.box_id];dr.reviewedOriginal.delete(b.box_id);}}
        dr.boxChoices.set(b.box_id,keep?'keep':'remove');
        S.cur.lastBoxChoice=b.box_id;
        touch();}
    async function applySuggestion(b,field){
        if(S.busy||!b.suggested_edit)return;
        const cur=S.cur;
        const accepted=await window.acvConfirm('Áp dụng gợi ý sửa box vào bản nháp của ảnh này?',{
            title:'Áp dụng gợi ý sửa box',okText:'Áp dụng',safeFocus:true,
            details:[['Ảnh',cur.item.image.file_name],['Box',b.class_name]],
        });
        if(!accepted||S.busy||S.cur!==cur)return;
        selectBox(b,true);
        if(field){
            cur.draft.reviewedOriginal.delete(b.box_id);
            setEdit(b,{[field]:structuredClone(b.suggested_edit[field])});
            return;
        }
        cur.draft.edits[b.box_id]=structuredClone(b.suggested_edit);cur.draft.reviewedOriginal.delete(b.box_id);touch();
    }
    function keepOriginal(b){if(S.busy)return;selectBox(b,true);delete S.cur.draft.edits[b.box_id];S.cur.draft.reviewedOriginal.add(b.box_id);
        if(!S.cur.draft.reason.trim())S.cur.draft.reason='Đã kiểm tra và chọn giữ nguyên box đang bị cảnh báo.';
        touch();}
    function boxTone(box,verdict){
        return !box||verdict==='Chưa có điểm'?'neutral':box.decision;
    }
    function boxCardHeading(index,label,score,tone){
        const head=el('span',null,{class:'box-card-head'});
        const identity=el('span',null,{class:'box-identity'});
        identity.append(el('span','#'+(index+1),{class:'box-index','data-tone':tone}),el('strong',label));
        head.append(identity,el('span',score,{class:'box-score','data-tone':tone}));
        return head;
    }
    function renderBoxes(){const host=$('boxes');host.replaceChildren();const updated=$('box-filter-update');
        const updatedRow=$('box-filter-update-row');updated.hidden=true;updatedRow.replaceChildren();
        const cur=S.cur;if(!cur?.result)return;const d=cur.result.decision,dr=cur.draft;
        const filter=$('box-filter').value;
        const items=logic.reviewBoxItems(cur.result,dr,filter);
        const hiddenByRoute=dr.route==='Manual'&&!dr.showOriginal;
        $('btn-next-box').disabled=S.busy||hiddenByRoute||!items.some(({box,needsReview,matches})=>
            matches&&needsReview&&previewRegionValid(dr.edits[box.box_id]?.xyxy||box.xyxy,cur.item.image.width,cur.item.image.height));
        if(hiddenByRoute)return;
        for(const {box:b,index,inDraft,matches,checkClass} of items){
            if(!matches&&b.box_id!==cur.lastBoxChoice)continue;
            const row=el('article',null,{class:'brow','data-box-id':b.box_id,'data-active':String(cur.active===b.box_id)});
            const edited=dr.edits[b.box_id];
            row.append(boxCardHeading(index,edited?.class_name||b.class_name,edited?'Chưa chấm lại':logic.boxScoreLabel(b),
                checkClass?'review':edited?'neutral':boxTone(b,b.verdict||aceVerdict(b,d.auto_blocked))));
            row.querySelector('.box-index').dataset.tone=checkClass?'review':logic.mark(d,dr,b).kind;
            if(checkClass){
                row.append(el('strong','Studio nhắc kiểm tra lớp bus / truck'),
                    el('p','Qwen đề xuất giữ. Box nhỏ nên khó nhìn rõ khoang khách hoặc thùng hàng. Phóng to để kiểm tra, rồi chọn Giữ hoặc Sửa lớp / tọa độ.',{class:'box-reason'}));
            }else if(b.score_kind===QWEN_QUALITY){
                const label={KEEP:'Giữ nguyên',RELABEL:'Đổi lớp',RESIZE:'Chỉnh khung',BOTH:'Đổi lớp và chỉnh khung',DELETE:'Kiểm tra để loại',UNCERTAIN:'Chưa chắc chắn'}[b.verdict];
                row.append(el('p',(edited?'Box gốc · '+logic.boxScoreLabel(b)+' · ':'Qwen · ')+label,{class:'box-reason'}));
            }else row.appendChild(el('p',edited?'Box đã sửa trong bản nháp':ACTIONS[b.suggested_action] || aceReasonPlain(b.reason_codes),{class:'box-reason'}));
            if(b.verdict==='UNCERTAIN'&&!dr.boxChoices.has(b.box_id))row.appendChild(el('strong','Chờ xác nhận giữ hoặc loại'));
            if(b.evidence)row.appendChild(el('p',b.evidence,{class:'box-reason'}));
            if(b.suggested_edit&&b.verdict)row.appendChild(el('p',b.suggested_edit.class_name+' · ['+b.suggested_edit.xyxy.map(value).join(', ')+']',{class:'helper'}));
            const actions=el('div',null,{class:'box-review-actions'});
            const focus=()=>focusBox(b.box_id,edited?.xyxy||b.xyxy);
            row.addEventListener('click',event=>{if(!event.target.closest('button,summary,input,select,label,details'))focus();});
            const viewBox=el('button',null,{type:'button',class:'box-preview-button','aria-label':'Xem box '+(index+1),onclick:focus});
            viewBox.insertAdjacentHTML('afterbegin',window.acvIcon('eye'));
            actions.append(viewBox);row.append(actions);
            if(['Full','Hybrid'].includes(dr.route)&&d.allowed_routes[dr.route]&&d.draft.Full.includes(b.box_id)){
                const decision=inDraft?'keep':'remove',reviewed=dr.boxChoices.get(b.box_id);
                actions.appendChild(boxChoiceControl({boxId:b.box_id,
                    value:reviewed===decision||(inDraft&&dr.reviewedOriginal.has(b.box_id))?decision:null,
                    disabled:S.busy,removeDisabled:!d.allowed_routes.Hybrid,
                    onKeep:()=>selectBox(b,true),onRemove:()=>selectBox(b,false)}));}
            if(b.requires_edit_review&&inDraft&&dr.route!=='Manual'){
                const tools=el('div',null,{class:'box-tools'});
                if(b.verdict==='BOTH'){
                    tools.append(el('button','Đổi lớp',{type:'button',onclick:()=>applySuggestion(b,'class_name')}),
                        el('button','Chỉnh khung',{type:'button',onclick:()=>applySuggestion(b,'xyxy')}));
                }else tools.appendChild(el('button','Dùng gợi ý sửa',{type:'button',onclick:()=>applySuggestion(b)}));
                tools.appendChild(el('button',dr.reviewedOriginal.has(b.box_id)?'✓ Đã duyệt giữ nguyên':'Giữ nhãn gốc',{type:'button',onclick:()=>keepOriginal(b)}));
                row.append(tools);
            }
            if(inDraft&&dr.route!=='Manual'){
                const details=el('details');
                details.append(el('summary','Sửa lớp / tọa độ'));
                details.ontoggle=()=>{
                    if(!details.open||details.childElementCount>1)return;
                    const edit=el('form',null,{class:'box-edit'}),select=el('select');
                    for(const name of S.classes)select.appendChild(el('option',name,{value:name}));
                    select.value=dr.edits[b.box_id]?.class_name || b.class_name;
                    select.addEventListener('change',()=>setEdit(b,{class_name:select.value}));
                    const classField=el('label','Lớp nhãn');
                    classField.append(select);edit.append(classField);
                    const coordinates=el('div',null,{class:'box-edit-coordinates',role:'group','aria-label':'Tọa độ (pixel)'});
                    const inputs=(dr.edits[b.box_id]?.xyxy || b.xyxy).map((v,i)=>{
                        const field=el('label',['X1','Y1','X2','Y2'][i]);
                        const input=el('input',null,{type:'number',step:'any',value:v,required:true});
                        field.append(input);coordinates.append(field);
                        return input;
                    });
                    const save=el('button','Lưu tọa độ',{type:'submit',class:'primary'});
                    save.insertAdjacentHTML('afterbegin',window.acvIcon('save'));
                    edit.addEventListener('submit',event=>{
                        event.preventDefault();
                        setEdit(b,{xyxy:inputs.map(input=>input.valueAsNumber)});
                    });
                    edit.append(coordinates,save);
                    details.append(edit);
                };
                row.append(details);
            }
            if(matches)host.appendChild(row);
            else {updated.hidden=false;updatedRow.appendChild(row);}
        }
        if(!host.childElementCount)host.appendChild(el('p','Không có box trong bộ lọc này.',{class:'helper'}));
    }
    function setEdit(b,patch){if(S.busy)return;const im=S.cur.item.image,e={...(S.cur.draft.edits[b.box_id] || {}),...patch};
        if(e.xyxy&&!previewRegionValid(e.xyxy,im.width,im.height))return report(Error('Tọa độ phải nằm trong ảnh và x1 < x2, y1 < y2.'));
        if(e.class_name===b.class_name)delete e.class_name;if(e.xyxy&&e.xyxy.every((v,i)=>Math.abs(v-b.xyxy[i])<1e-6))delete e.xyxy;
        if(Object.keys(e).length)S.cur.draft.edits[b.box_id]=e;else delete S.cur.draft.edits[b.box_id];
        S.cur.lastBoxChoice=b.box_id;touch();}
    function renderMissing(){const host=$('missing-candidates');host.replaceChildren();const cur=S.cur;if(!cur?.result)return;
        const candidates=cur.result.missing_candidates || [];
        const scan=cur.result.assessment?.vlm?.missing_scan;
        const grouped=cur.result.assessment?.vlm?.single_pass;
        if(grouped){
            if(grouped.class_counts){
                const counts=Object.entries(grouped.class_counts);
                const omitted=counts.filter(([,n])=>n==null).map(([name])=>name);
                if(omitted.length)host.append(el('p','Qwen chưa trả danh sách riêng cho '+omitted.join(', ')+'. Kiểm tra thêm bằng mắt.',{class:'note'}));
                const summary=el('details');
                summary.append(el('summary','BDD10 · Qwen trả '+(counts.length-omitted.length)+'/'+counts.length+' danh sách lớp'),
                    el('p','Số vùng trước khi lọc trùng và đối chiếu nhãn gốc. Số 0 nghĩa là Qwen trả danh sách rỗng.',{class:'helper'}),
                    el('p',counts.map(([name,n])=>name+' × '+(n??'—')).join(' · '),{class:'helper'}));
                host.append(summary);
            }else if(Number.isInteger(grouped.cars_reported)){
                host.append(el('p','Qwen liệt kê '+grouped.cars_reported+' ô tô trong mục car. Sau đối chiếu còn '+grouped.cars_missing+' ô tô nghi thiếu.',{class:'helper'}));
            }else if(grouped.cars_reported===null){
                host.append(el('p','Qwen chưa trả danh sách ô tô riêng. Kiểm tra lại các làn xe phía xa.',{class:'note'}));
            }
            if(grouped.incomplete||grouped.near_limit)host.append(el('p','Qwen có thể chưa liệt kê hết vật thể. Kiểm tra thêm bằng mắt.',{class:'note'}));
            if(cur.result.assessment.vlm.errors?.includes('invented_objects'))host.append(el('p','Qwen vẽ nhiều khung theo khuôn lặp. Các gợi ý còn lại cũng có thể sai, không nên thêm hàng loạt.',{class:'note'}));
            if(grouped.conflicts)host.append(el('p',grouped.conflicts+' vị trí đã có nhãn nhưng Qwen nhận ra lớp khác. Xem các box chưa chắc.',{class:'note'}));
            host.append(el('p','Qwen · 1 lượt · Đã lọc '+grouped.matched_or_duplicate+' vùng trùng hoặc đã có nhãn.',{class:'helper'}));
            if(grouped.invalid||grouped.repeated)host.append(el('p','Tọa độ lỗi hoặc lặp đã lọc · '+(grouped.invalid+grouped.repeated),{class:'note'}));
            if(grouped.capped.length)host.append(el('p','Đã chạm giới hạn gợi ý cho '+grouped.capped.join(', ')+'. Kiểm tra thêm bằng mắt.',{class:'note'}));
        }
        const extra=cur.result.assessment?.vlm?.independent_pass;
        if(extra?.status==='ok')host.append(el('p','Phiên cũ (2 lượt) · Qwen đã đề xuất thêm '+extra.added+' vùng cần duyệt.',{class:'helper'}));
        if(extra?.repeated)host.append(el('p','Đã lọc '+extra.repeated+' vùng có tọa độ lặp đều. Hãy kiểm tra thêm bằng mắt.',{class:'note'}));
        if(extra?.status==='failed')host.append(el('p','Lượt quét ảnh riêng bị lỗi. Chỉ có kết quả lượt đầu.',{class:'note'}));
        if(scan?.status==='unavailable')host.append(el('p','Không quét được YOLO11s. Hãy kiểm tra vùng thiếu thủ công.',{class:'note'}));
        else if(scan&&cur.result.vlm_profile!=='local_4b_tiles')host.append(el('p','Phiên cũ có bước quét YOLO11s. Chọn Cấu hình hiện tại và chấm lại để chỉ dùng Qwen tìm vùng thiếu.',{class:'note'}));
        if(!candidates.length&&cur.result.scoring_method==='vlm'){
            const valid=cur.result.stages?.scoring?.status==='ok';
            host.append(el('p',valid?'Qwen chưa đề xuất vùng nào. Ảnh vẫn có thể còn vật thể chưa gán nhãn.':'Phản hồi chưa đầy đủ. Chưa thể kết luận ảnh có thiếu nhãn hay không.',{class:'note'}));
            return;
        }
        if(!candidates.length){host.append(el('p','Ảnh này chưa có vùng nghi thiếu.',{class:'note'}));return;}
        host.appendChild(el('h3','Vùng nghi thiếu · '+candidates.length));host.appendChild(el('p','Gợi ý từ model, chưa phải nhãn đúng. Xem vùng trước khi thêm.',{class:'helper'}));
        if(scan?.status==='ok'){
            host.append(el('p','YOLO11s đề xuất '+scan.proposed+' vùng · gửi Qwen '+scan.sent+' · Qwen đồng ý '+scan.confirmed+'.',{class:'helper'}));
        }
        const counts=new Map();
        for(const c of candidates)counts.set(c.class_name,(counts.get(c.class_name)||0)+1);
        host.append(el('p',[...counts].map(([name,n])=>name+' × '+n).join(' · '),{class:'helper'}));
        const selectedClass=$('class-filter').value;
        const rows=[...candidates.entries()];
        if(selectedClass)rows.sort(([,a],[,b])=>Number(b.class_name===selectedClass)-Number(a.class_name===selectedClass));
        for(const [index,c] of rows){
            const card=el('article',null,{class:'brow missing-card','data-candidate-id':c.candidate_id});
            const added=cur.draft.addedIds.has(c.candidate_id);
            const focus=()=>focusBox(c.candidate_id,c.xyxy);
            card.addEventListener('click',event=>{if(!event.target.closest('button'))focus();});
            if(c.source==='yolo11s'){
                const note=c.certain?'YOLO11s · Qwen đồng ý':c.sent_to_qwen?'YOLO11s · Qwen chưa xác nhận':'YOLO11s · chưa gửi Qwen';
                card.append(el('p',note,{class:'helper'}));
            }else if(cur.result.scoring_method==='vlm')card.append(el('p',c.independent_pass?'Qwen · Quét ảnh riêng':'Qwen đề xuất trực tiếp',{class:'helper'}));
            if(c.evidence)card.append(el('p',c.evidence,{class:'helper'}));
            if(c.certain===false)card.append(el('p','Chưa chắc · không tính vào công sửa',{class:'helper'}));
            card.append(boxCardHeading(index,c.class_name,added?'Đã thêm':'Chưa thêm','missing'));
            const tools=el('div',null,{class:'box-review-actions'});
            const eye=el('button',null,{type:'button',class:'box-preview-button','aria-label':'Xem vùng '+(index+1),onclick:focus});
            eye.innerHTML=window.acvIcon('eye');
            tools.append(eye);
            const add=el('button',cur.draft.addedIds.has(c.candidate_id)?'Bỏ chọn thêm':'Thêm vào nháp',{type:'button',onclick:()=>{
                if(S.busy)return;logic.toggleCandidate(cur.result,cur.draft,c.candidate_id);touch();}});
            add.insertAdjacentHTML('afterbegin',window.acvIcon(added?'x-circle':'plus'));
            add.disabled=!cur.result.decision.allowed_routes.Hybrid||!previewRegionValid(c.xyxy,cur.item.image.width,cur.item.image.height);tools.appendChild(add);card.appendChild(tools);host.appendChild(card);}
    }
    function computeDevice(device) {
        if (!device) return '';
        if (device === 'cpu') return 'CPU';
        if (/^(cuda|mps|xpu|\d)/i.test(device)) return 'GPU';
        return '';
    }
    const queueUrl = '/api/scoring-queue';
    let scoringJob = null;
    let submittingScore = false;
    let stoppingScore = false;
    let lastScoredContext;
    let restoringScoring=false;
    let followingScoring=false;
    let scoringStorageKey;
    const queueActive = job => ['queued','running','cancelling'].includes(job.status);

    let queueNoticeTimer;
    function syncScoreControl(active=Boolean(scoringJob||submittingScore)){
        const menu=$('score-menu'),stop=$('btn-stop');
        if(active)menu.open=false;
        menu.hidden=active;
        menu.inert=S.busy||frameLoading||!reviewItems().length;
        stop.hidden=!active;
        stop.disabled=active&&(stoppingScore||S.stop);
    }
    function syncTimelineScoring(job,active){
        const tl=$('frame-timeline');
        tl.classList.toggle('is-scoring',active&&!!job);
        if(active&&job)tl.style.setProperty('--score-pct',(job.total?Math.round(job.done/job.total*100):0)+'%');
        else tl.style.removeProperty('--score-pct');
    }

    function queuePanel(text,job){
        const panel=$('scoring-queue-progress'),bar=$('scoring-progress-bar'),percent=$('scoring-progress-percent');
        const active=job?queueActive(job):Boolean(scoringJob||submittingScore);
        clearTimeout(queueNoticeTimer);
        panel.hidden=false;
        if($('scoring-status').textContent!==text)$('scoring-status').textContent=text;
        $('scoring-progress-row').hidden=Boolean(job&&!active);
        percent.hidden=!(job?.total>0);
        if(job?.total>0){
            bar.max=job.total;bar.value=job.done;
            percent.textContent=Math.round(bar.value/bar.max*100)+'%';
        }else bar.removeAttribute('value');
        syncTimelineScoring(job,active);
        syncScoreControl(active);
        if(job&&!active&&!job.first_error)queueNoticeTimer=setTimeout(()=>{panel.hidden=true;},6500);
    }

    function renderScoringJob(job){
        const active=queueActive(job);
        const status=job.status==='completed'?'Hoàn tất':window.acvScoringQueue.label(job.status);
        const parts=[job.dataset || scoringJob.dataset,status];
        if(job.scoring_method==='vlm'){
            parts.push(vlmName(job.vlm_profile));
            if(active&&job.current&&job.image_started_at){
                const seconds=Math.max(0,Math.floor(Date.now()/1000-job.image_started_at));
                parts.push('Ảnh hiện tại · '+Math.floor(seconds/60)+' phút '+seconds%60+' giây');
            }
            if(job.not_run)parts.push(job.not_run+' ảnh chưa chạy');
            if(job.usage?.total_tokens)parts.push(value(job.usage.total_tokens)+' token · '+(job.usage.cost_usd!=null?'đã trừ '+usd(job.usage.cost_usd):'ước tính '+usd(job.usage.estimated_cost_usd)));
            if(job.usage?.cost_unknown)parts.push('có yêu cầu chưa rõ chi phí');
        }
        if(job.status==='queued')parts.push('Vị trí '+(job.position ?? '—'));
        if(job.status==='cancelling')parts.push('Dừng sau ảnh đang xử lý');
        if(job.device==='gpu_wait')parts.push('Đang chờ GPU');
        else if(job.fallback)parts.push('Đang dùng CPU do GPU không khả dụng');
        else {
            const hardware=computeDevice(job.device || job.last?.device);
            if(hardware)parts.push(hardware);
        }
        if(job.current)parts.push(job.current.name);
        parts.push(`Đã xử lý ${job.done}/${job.total} ảnh`);
        if(job.done||!active)parts.push(`${job.failed} lỗi`,`${job.unscored} chưa có điểm`,job.elapsed_ms.toLocaleString('vi-VN')+' ms xử lý');
        queuePanel(parts.join(' · '),job);
        const stop=$('btn-stop');
        stop.hidden=!active;
        stop.disabled=job.status==='cancelling'||stoppingScore||S.stop;
        $('stop-action-label').textContent=job.status==='cancelling'?'Đang dừng…':'Dừng';
    }

    async function stopScoring(){
        if(stoppingScore||S.stop||(!scoringJob&&!submittingScore))return;
        S.stop=true;
        if(!scoringJob){$('btn-stop').disabled=true;return;}
        await cancelScoring();
    }

    async function cancelScoring(){
        stoppingScore=true;
        $('btn-stop').disabled=true;
        const request=scoringJob;
        try{
            const job=await api(queueUrl+'/'+request.id+'/cancel',{method:'POST'});
            if(scoringJob===request)renderScoringJob(job);
        }catch(error){
            S.stop=false;
            if(scoringJob===request){$('btn-stop').disabled=false;report(error);}
        }finally{stoppingScore=false;syncScoreControl();}
    }

    async function restoreScoringProgress(){
        if(restoringScoring||scoringJob||!reviewStorageKey)return;
        const key=reviewStorageKey+':scoring';
        let saved;
        try{saved=JSON.parse(localStorage.getItem(key));}catch{return;}
        if(!saved?.id)return;
        restoringScoring=true;
        try{
            const job=await api(queueUrl+'/'+encodeURIComponent(saved.id)+'?summary=true');
            if(reviewStorageKey+':scoring'!==key||scoringJob)return;
            scoringStorageKey=key;
            scoringJob=saved;
            await followScoring(job);
        }catch(error){
            if([403,404].includes(error.status)){
                try{localStorage.removeItem(key);}catch{}
            }
        }finally{restoringScoring=false;}
    }
    async function followScoring(job){
        if(followingScoring||!scoringJob)return;
        followingScoring=true;
        try{await pollScoring(job);}
        finally{followingScoring=false;}
    }
    async function pollScoring(job){
        const request=scoringJob;
        $('btn-resume-queue').hidden=true;
        try{
            job ||= await api(queueUrl+'/'+request.id+'?summary=true');
            renderScoringJob(job);
            let lastSyncedDone=job.done||0;
            while(queueActive(job)){
                await new Promise(resolve=>setTimeout(resolve,850));
                job=await api(queueUrl+'/'+job.id+'?summary=true');
                renderScoringJob(job);
                if((job.done||0)>lastSyncedDone && contextKey()===request.context){
                    lastSyncedDone=job.done||0;
                    reloadSummary().catch(()=>{});
                }
            }
        }catch(error){
            $('btn-resume-queue').hidden=false;
            $('btn-stop').hidden=true;
            queuePanel(request.dataset+' · Chưa đọc được trạng thái lượt chấm. Bấm Xem lại tiến trình để tiếp tục.');
            throw error;
        }
        scoringJob=null;
        try{
            if(scoringStorageKey&&JSON.parse(localStorage.getItem(scoringStorageKey))?.id===request.id)
                localStorage.removeItem(scoringStorageKey);
        }catch{}
        scoringStorageKey=null;
        if(job.done>0)lastScoredContext=request.context;
        $('btn-stop').hidden=true;
        const error=job.first_error;
        const sample=error || job.last;
        const diagnostics={
            job_id:job.id,dataset_id:job.dataset_id,profile:job.profile,source:job.source,
            scoring_method:job.scoring_method,prelabel_pipeline:job.prelabel_pipeline,model:job.model,
            wait_ms:job.wait_ms,run_elapsed_ms:job.elapsed_ms,total:job.total,done:job.done,failed:job.failed,unscored:job.unscored,
            ...sample?.diagnostics,image_id:sample?.id,image_name:sample?.name,
        };
        if(error){
            const errors=$('scoring-errors'),list=errors.querySelector('ul');
            let failures=[error];
            try{
                const detail=await api(queueUrl+'/'+request.id);
                failures=detail.images.filter(image=>image.status==='error');
            }catch{}
            list.replaceChildren(...failures.map(image=>el('li',[
                image.name,image.error_code,window.acvScoringQueue.stageLabel(image.stage),image.detail,
            ].filter(Boolean).join(' · '))));
            errors.hidden=false;
            window.acvStudioFeedback?.detected({
                ...request.feedback,image_id:error.id,stage:error.stage,diagnostics,
                error_code:error.error_code || 'SCORING_FAILED',
                outcome:error.outcome,detail:error.detail || $('scoring-status').textContent,
            });
        }
        if(contextKey()===request.context){
            await reloadSummary();
            await frameIdle;
            if(contextKey()===request.context){
                if(S.cur&&!S.cur.draft?.dirty)await openImage(S.cur.image_id,true);
                invalidatePlan();
            }
        }
    }

    async function enqueueScoring(scope){
        if(scoringJob)throw Error('Xem lại tiến trình lượt đang chấm trước khi tạo lượt mới.');
        const items=reviewItems(),single=scope==='current';
        const chosen=single?items.filter(item=>item.image_id===S.cur?.image_id):
            scope==='pending'?items.filter(isUnprocessed):items;
        if(!chosen.length)throw Error('Không có ảnh phù hợp để xử lý.');
        const approved=selectedMethod()==='vlm'?0:chosen.filter(hasApprovedDraft).length;
        if(approved&&!(await window.acvConfirm(
            `Lượt này có ${approved} ảnh đã duyệt. Chấm lại sẽ yêu cầu duyệt lại bản nháp của những ảnh được cập nhật. Tiếp tục?`,
            {title:'Chấm lại ảnh đã duyệt',okText:'Chấm lại',danger:true})))return;
        if(!(await dirtyAllowed()))return;
        let consent={};
        if(selectedMethod()==='vlm'){
            if(scoringChoice[3]!==QWEN_PROFILE)throw Error('Bộ chấm này đã được gỡ, chỉ xem được kết quả cũ. Chọn PAL5 hoặc Qwen3.8-Flash (Alibaba) để chấm.');
            const status=await statusFor(scoringChoice[3]);
            if(!status.ready)throw Error(status.error||vlmName(scoringChoice[3])+' chưa sẵn sàng.');
            if(scoringChoice[4]&&scoringChoice[4]!==status.run)throw Error('Đây là phiên cũ. Chọn cấu hình hiện tại để chấm.');
            if(status.requires_external_consent){
                const accepted=await window.acvConfirm('Tôi có quyền gửi '+chosen.length+' ảnh và nhãn gốc của bộ '+S.summary.dataset.name+
                    ' đến '+status.provider_label+'. Lượt này có thể phát sinh phí. Mỗi ảnh gửi một lần, hết ngân sách thì dừng.',
                    {title:'Xác nhận gửi ảnh ra ngoài',okText:'Đồng ý gửi lượt này',safeFocus:true,details:[
                        ['Model',status.model],...cloudPlace(status),['Số ảnh',chosen.length],
                        ['Ước tính tối đa',usd(chosen.length*status.max_cost_per_image_usd,3)],
                        ['Ngân sách còn',usd(Math.max(0,status.budget_limit_usd-status.budget_used_usd),4)],
                    ]});
                if(!accepted)return;
                consent.external_consent=true;
            }
            scoringChoice[4]=status.run;
        }
        const feature=single?'Chấm ảnh này':'Chấm toàn bộ',dataset=S.summary.dataset.name;
        const submission={dataset,single,context:contextKey(),feedback:feedbackContext({feature})};
        submittingScore=true;S.stop=false;
        $('scoring-errors').hidden=true;
        $('scoring-errors').open=false;
        const stop=$('btn-stop');
        stop.hidden=false;stop.disabled=false;$('stop-action-label').textContent='Dừng';
        queuePanel(dataset+' · Đang đưa vào hàng đợi…');
        let job;
        try{
            job=await api(queueUrl,json('POST',{
                dataset_id:S.dsId,image_ids:chosen.map(item=>item.image_id),scope,...processBody(),...consent,
            }));
        }catch(error){
            $('scoring-queue-progress').hidden=true;
            syncTimelineScoring(null,false);
            stop.hidden=true;
            throw error;
        }finally{submittingScore=false;}
        if(S.cur?.draft)S.cur.draft.dirty=false;
        rememberReview();
        scoringJob={...submission,id:job.id};
        scoringStorageKey=reviewStorageKey?reviewStorageKey+':scoring':null;
        try{if(scoringStorageKey)localStorage.setItem(scoringStorageKey,JSON.stringify(scoringJob));}catch{}
        if(S.stop&&queueActive(job))await cancelScoring();
        await followScoring(job);
    }
    const saveDraftDialog=$('save-draft-dialog'), decisionNote=$('override-reason');
    const noteTemplateButton=$('btn-draft-note-template'), reasonPlaceholder='[ghi lý do]';
    decisionNote.addEventListener('input',()=>{
        decisionNote.setCustomValidity('');
        noteTemplateButton.disabled=Boolean(decisionNote.value.trim());
    });
    noteTemplateButton.addEventListener('click',()=>{
        const {result,draft}=S.cur;
        const boxes=logic.sentIds(result.decision,draft).size+logic.candidateIds(result,draft).length;
        decisionNote.value='Tôi chọn '+draft.route+' · '+boxes+' box sẽ gửi CVAT. Lý do: '+reasonPlaceholder;
        decisionNote.dispatchEvent(new Event('input'));
        decisionNote.focus();
        decisionNote.setSelectionRange(decisionNote.value.length-reasonPlaceholder.length,decisionNote.value.length);
    });
    saveDraftDialog.querySelector('form').addEventListener('submit',event=>{
        if(event.submitter?.value==='save'&&((decisionNote.required&&!decisionNote.value.trim())||decisionNote.value.includes(reasonPlaceholder))){
            event.preventDefault();
            decisionNote.setCustomValidity('Nhập ghi chú quyết định trước khi lưu.');
            decisionNote.reportValidity();
        }
    });
    function confirmDraftSave(cur){
        const dr=cur.draft;
        const required=Boolean(logic.needsReason(cur.result.decision,dr)||dr.reviewedOriginal.size);
        $('save-draft-context').textContent=cur.item.image.file_name+' · '+dr.route;
        $('save-draft-reason-state').textContent=required?'(bắt buộc)':'(tùy chọn)';
        const help=$('save-draft-reason-help');
        help.hidden=!required;
        help.textContent=required?'Ghi rõ vì sao bạn thay đổi gợi ý hoặc giữ box bị cảnh báo.':'';
        decisionNote.required=required;
        decisionNote.value=dr.reason;
        decisionNote.setCustomValidity('');
        noteTemplateButton.disabled=Boolean(dr.reason.trim());
        return new Promise(resolve=>{
            saveDraftDialog.returnValue='cancel';
            saveDraftDialog.addEventListener('close',()=>{
                resolve(saveDraftDialog.returnValue==='save'?decisionNote.value.trim():null);
            },{once:true});
            saveDraftDialog.showModal();
            if(required&&!dr.reason.trim())decisionNote.focus();
        });
    }
    function syncDraftSaveActions(){
        const disabled=!S.cur?.result||!S.cur.draft?.route||S.busy;
        $('btn-save-draft').disabled=disabled;
        $('btn-save-next').hidden=!nextReviewImage();
        $('btn-save-next').disabled=disabled;
        const menu=$('save-menu');
        menu.hidden=!S.cur;
        menu.inert=S.busy;
        if(menu.inert)menu.open=false;
    }
    const draftHistoryDialog=$('draft-history-dialog');
    const draftHistoryImage=$('draft-history-image');
    const draftHistoryTime=new Intl.DateTimeFormat('vi-VN',{
        dateStyle:'short',timeStyle:'medium',timeZone:'Asia/Ho_Chi_Minh',hourCycle:'h23',
    });
    let draftHistoryOffset=0,draftHistoryPageSize=0,draftHistoryRequest;
    function draftHistoryEntry(entry){
        const title={saved:'Lưu bản nháp',pal5:'Áp dụng gợi ý của bộ chấm',reset:'Khôi phục gợi ý',legacy:'Bản nháp đã lưu trước đây'}[entry.kind];
        const sourceLabel=entry.source==='detector'?'Pre-label':'Nhãn có sẵn';
        const date=new Date(entry.time||'');
        const timestamp=Number.isFinite(date.getTime())?draftHistoryTime.format(date):'Chưa rõ thời gian';
        const card=el('article',null,{class:'draft-history-entry'});
        card.append(el('strong',title),el('p',timestamp+' · '+sourceLabel,{class:'note'}));
        if(entry.kind==='reset'&&entry.route_before){
            card.append(el('p','Bỏ bản nháp '+entry.route_before+
                (entry.sent_before==null?'':' · '+entry.sent_before+' box đã chọn gửi')));
        }else if(entry.route){
            const route=entry.route_before&&entry.route_before!==entry.route?entry.route_before+' → '+entry.route:entry.route;
            const sent=entry.sent_after==null?'':' · Box gửi '+entry.sent_before+' → '+entry.sent_after;
            card.append(el('p',route+sent));
        }
        if(entry.reason)card.append(el('p','Ghi chú quyết định · '+entry.reason,{class:'note'}));
        if(entry.changes?.length){
            const changes=el('details'),list=el('ul');
            const label=entry.compared_to==='saved'?'so với lần lưu trước':'so với gợi ý ban đầu';
            changes.append(el('summary',entry.changes.length+' box thay đổi '+label));
            const describe=box=>box.class_name+' ['+box.xyxy.map(coordinate=>value(coordinate)).join(' · ')+']';
            for(const {before,after} of entry.changes){
                const description=before&&after?'Sửa · '+describe(before)+' → '+describe(after):
                    after?'Thêm vào nháp · '+describe(after):'Bỏ khỏi nháp · '+describe(before);
                list.append(el('li',description));
            }
            changes.append(list);card.append(changes);
        }
        return card;
    }
    async function loadDraftHistory(offset=0){
        draftHistoryRequest?.abort();
        const request=new AbortController();
        draftHistoryRequest=request;
        const list=$('draft-history-list'),status=$('draft-history-status');
        const previous=$('draft-history-prev'),next=$('draft-history-next'),reload=$('draft-history-reload');
        list.replaceChildren();list.setAttribute('aria-busy','true');
        status.textContent='Đang tải lịch sử…';
        previous.hidden=next.hidden=true;reload.disabled=true;
        try{
            const path=itemPath(draftHistoryImage.value)+'/draft-history?offset='+offset+'&'+summaryQuery();
            const history=await api(path,{signal:request.signal});
            if(request.signal.aborted||!draftHistoryDialog.open)return;
            draftHistoryOffset=offset;draftHistoryPageSize=history.limit;
            list.replaceChildren(...history.entries.map(draftHistoryEntry));list.scrollTop=0;
            status.textContent=history.total
                ? (offset+1)+'–'+(offset+history.entries.length)+' / '+history.total+' mục'
                : 'Ảnh này chưa có thay đổi đã lưu.';
            previous.hidden=offset===0;
            next.hidden=offset+history.entries.length>=history.total;
        }catch(error){
            if(!request.signal.aborted)status.textContent='Không tải được lịch sử. '+error.message;
        }finally{
            if(draftHistoryRequest===request){list.removeAttribute('aria-busy');reload.disabled=false;}
        }
    }
    $('btn-draft-history').onclick=()=>{
        draftHistoryImage.replaceChildren(...reviewItems().map((row,index)=>
            el('option',(index+1)+' · '+row.file_name,{value:row.image_id})));
        draftHistoryImage.value=S.cur.image_id;
        draftHistoryDialog.showModal();
        void loadDraftHistory();
    };
    draftHistoryImage.onchange=()=>void loadDraftHistory();
    $('draft-history-reload').onclick=()=>void loadDraftHistory();
    $('draft-history-prev').onclick=()=>void loadDraftHistory(Math.max(0,draftHistoryOffset-draftHistoryPageSize));
    $('draft-history-next').onclick=()=>void loadDraftHistory(draftHistoryOffset+draftHistoryPageSize);
    draftHistoryDialog.addEventListener('close',()=>{
        draftHistoryRequest?.abort();
        $('save-menu').querySelector('summary').focus({preventScroll:true});
    });
    async function saveDraft(){const cur=S.cur;if(!cur?.result)throw Error('Chấm ảnh trước khi duyệt.');const dr=cur.draft;
        try{
            const issue=logic.saveIssue(cur.result,dr);
            cur.saveIssue=issue?.kind==='reason'?null:issue;
            renderSaveFeedback();
            if(cur.saveIssue){
                $('draft-save-feedback').scrollIntoView({block:'nearest'});
                throw Error(cur.saveIssue.message);}
            const reason=await confirmDraftSave(cur);
            if(reason===null)return false;
            if(reason!==dr.reason){
                dr.reason=reason;dr.dirty=true;dr.saved=false;rememberReview();invalidatePlan();
            }
            message('Đang lưu bản nháp…',false,{persist:true});
            const saved=await api('/m31/ace/ds/'+S.dsId+'/item/'+encodeURIComponent(cur.image_id)+'/draft',json('PUT',logic.draftBody(cur.result,dr,source())));
            cur.result.draft=saved;
            if(saved.pending_edit_box_ids?.length)throw Error('Bản nháp vẫn còn box cần xử lý gợi ý sửa.');
            dr.dirty=false;dr.saved=true;invalidatePlan();await reloadSummary();rememberReview();renderImage();message('Đã duyệt bản nháp. Chưa gửi nhãn sang CVAT.');
            return true;
        }catch(error){cur.saveIssue ||= {kind:'server',message:error.message};renderSaveFeedback();throw error;}}
    let suggestionRows=[], selectedSuggestions=new Set(), suggestionIndex=0, suggestionPreviewEpoch=0;
    let suggestionViewport, suggestionImageUrl;
    function setSuggestionLoading(loading){
        const preview=$('suggestion-preview');
        if(loading)preview.setAttribute('aria-busy','true');else preview.removeAttribute('aria-busy');
        preview.querySelector('.suggestion-image-grid').inert=loading;
        const total=suggestionRows.length;
        for(const button of suggestionNavButtons)
            button.disabled=loading||(Number(button.dataset.suggestionOffset)<0?suggestionIndex===0:suggestionIndex>=total-1);
        for(const button of suggestionFrameTriggers)button.disabled=loading;
        for(const button of suggestionFrameList.children)button.disabled=loading;
        $('suggestion-frame-select').disabled=loading;
        $('suggestion-zoom').disabled=loading||!suggestionImageUrl;
        updateSuggestionSelection();
    }
    const suggestionFrames=new Map();
    function updateSuggestionSelection(){
        const plan=S.suggestionPlan;
        const selected=suggestionRows.filter(row=>selectedSuggestions.has(row.image_id));
        for(const card of $('suggestions-summary').children){
            const metric=card.dataset.metric;
            card.querySelector('strong').textContent=selected.reduce((total,row)=>total+row.counts[metric],0);
        }
        $('suggestions-note').textContent=selected.length+'/'+plan.ready_images+' ảnh được chọn · '
            +plan.preserved_images+' ảnh đã duyệt được giữ nguyên · '+plan.blocked_images+' ảnh chưa đủ điều kiện.';
        const loading=$('suggestion-preview').hasAttribute('aria-busy');
        $('btn-approve-suggestions').disabled=loading||!selected.length||!suggestionImageUrl;
        $('suggestion-select-all').disabled=loading||selected.length===suggestionRows.length;
        $('suggestion-clear-all').disabled=loading||!selected.length;
        const current=suggestionRows[suggestionIndex];
        $('suggestion-frame-select').checked=Boolean(current&&selectedSuggestions.has(current.image_id));
    }
    function selectSuggestion(row,checked){
        if(checked)selectedSuggestions.add(row.image_id);
        else selectedSuggestions.delete(row.image_id);
        updateSuggestionSelection();
    }
    function suggestionImage(host,image,boxes){
        const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
        svg.setAttribute('viewBox','0 0 '+image.width+' '+image.height);
        const pixels=document.createElementNS(ns,'image');
        pixels.setAttribute('width',image.width);pixels.setAttribute('height',image.height);
        svg.append(pixels);
        for(const box of boxes){
            if(!previewRegionValid(box.xyxy,image.width,image.height))continue;
            const [x,y,x2,y2]=box.xyxy,rect=document.createElementNS(ns,'rect');
            const color=box.added?'#c5a3ff':'#4fc28f';
            for(const [key,value] of Object.entries({x,y,width:x2-x,height:y2-y,fill:'transparent',
                stroke:color,'stroke-width':2,'vector-effect':'non-scaling-stroke'}))
                rect.setAttribute(key,value);
            const title=document.createElementNS(ns,'title');
            const label=box.label||box.class_name||box.label_raw||'';
            const hasConfidence=Number.isFinite(box.confidence)&&box.confidence>=0&&box.confidence<=1;
            const confidence=hasConfidence?' · '+(box.added?'Conf model ':box.edited?'Conf gốc ':'Conf ')+
                (box.confidence*100).toLocaleString('vi-VN',{maximumFractionDigits:1})+'%':'';
            title.textContent=label+confidence;
            rect.append(title);svg.append(rect);
            appendPreviewCaption(svg,rect,title.textContent,color,hasConfidence);
        }
        host.replaceChildren(svg);
        return svg;
    }
    function clearSuggestionImages(){
        suggestionViewport?.destroy();
        suggestionViewport=null;
        if(suggestionImageUrl)URL.revokeObjectURL(suggestionImageUrl);
        suggestionImageUrl=null;
        $('suggestion-original').replaceChildren();
        $('suggestion-proposed').replaceChildren();
    }
    function loadSuggestionFrame(row,priority='high'){
        const existing=suggestionFrames.get(row.image_id);
        if(existing){
            suggestionFrames.delete(row.image_id);suggestionFrames.set(row.image_id,existing);
            return existing;
        }
        const item=S.cur?.image_id===row.image_id&&S.cur.result?.result_id===row.body.result_id ? Promise.resolve(S.cur.item) :
            api(reviewItemUrl(row.image_id),{priority,signal:AbortSignal.timeout(20000)});
        const request={item,original:fetchPreviewOriginal(datasetImage(S.dsId,row.image_id),priority)};
        suggestionFrames.set(row.image_id,request);
        item.catch(()=>{if(suggestionFrames.get(row.image_id)===request)suggestionFrames.delete(row.image_id);});
        if(suggestionFrames.size>3)suggestionFrames.delete(suggestionFrames.keys().next().value);
        return request;
    }
    async function showSuggestion(index){
        const row=suggestionRows[index];
        if(!row||$('suggestion-preview').hasAttribute('aria-busy'))return;
        const oldFocus=document.activeElement;
        suggestionIndex=index;
        const epoch=++suggestionPreviewEpoch;
        $('suggestion-preview').hidden=false;
        $('suggestion-frame-name').textContent=row.file_name;
        $('suggestion-frame-name').title=row.file_name;
        $('suggestion-frame-counter').textContent=(index+1)+' / '+suggestionRows.length;
        for(const [offset,button] of [...$('suggestion-frame-list').children].entries()){
            if(offset===index)button.setAttribute('aria-current','true');else button.removeAttribute('aria-current');
        }
        $('suggestion-frame-select').checked=selectedSuggestions.has(row.image_id);
        setSuggestionLoading(true);
        $('suggestion-image-retry').hidden=true;
        $('suggestion-preview-status').textContent='Đang tải ảnh…';
        try{
            const {item:metadata,original:originalRequest}=loadSuggestionFrame(row);
            const item=await metadata;
            if(epoch!==suggestionPreviewEpoch||!$('suggestions-dialog').open)return;
            const result=item.results[source()];
            if(S.suggestionContext!==contextKey()||result?.result_id!==row.body.result_id)
                throw Error('Kết quả ảnh đã thay đổi. Mở lại gợi ý của bộ chấm.');
            clearSuggestionImages();
            const url=datasetImage(S.dsId,row.image_id);
            const confidenceById=item.preview_confidence?.[source()]||{};
            const labels=logic.overlayItems(item,source(),'original',result,null).map(box=>({
                ...box,confidence:confidenceById[box.box_id]??box.confidence,
            }));
            const original=suggestionImage($('suggestion-original'),item.image,labels);
            const proposed=suggestionImage($('suggestion-proposed'),item.image,row.boxes.map(box=>({
                ...box,confidence:confidenceById[box.box_id],
            })));
            suggestionViewport=linkedPreviewViewports([original,proposed],{...item.image,
                onChange:(_view,percent)=>{$('suggestion-zoom-label').textContent=percent+'%';}});
            for(const [svg,label] of [[original,'Ảnh và nhãn gốc'],[proposed,'Bản nháp theo gợi ý']])
                svg.setAttribute('aria-label',label+' · Giữ chuột phải để kéo, lăn chuột để zoom');
            const loaded=await showPreviewPixels(originalRequest,url,()=>epoch===suggestionPreviewEpoch&&$('suggestions-dialog').open,(imageUrl,final)=>{
                if(imageUrl)for(const svg of [original,proposed])svg.firstElementChild.setAttribute('href',imageUrl);
                if(final)suggestionImageUrl=imageUrl;
                else $('suggestion-preview-status').textContent='Đang tải ảnh gốc…';
            });
            if(epoch!==suggestionPreviewEpoch||!$('suggestions-dialog').open)return;
            $('suggestion-preview-status').textContent=loaded?row.counts.original+' box gốc · '+row.counts.sent+' box theo gợi ý · '+row.body.route:'Không tải được ảnh gốc.';
            $('suggestion-image-retry').hidden=loaded;
            for(const adjacent of [suggestionRows[index+1],suggestionRows[index-1]])
                if(adjacent&&!navigator.connection?.saveData)loadSuggestionFrame(adjacent,'low');
        }catch(error){
            if(epoch===suggestionPreviewEpoch){
                clearSuggestionImages();
                $('suggestion-preview-status').textContent=error.message;
                $('suggestion-image-retry').hidden=false;
            }
        }finally{
            if(epoch===suggestionPreviewEpoch){
                setSuggestionLoading(false);
                if(oldFocus?.closest('#suggestion-preview')&&!$('suggestions-dialog').contains(document.activeElement))
                    $('suggestion-frame-name').focus({preventScroll:true});
            }
        }
    }
    const suggestionNavButtons=document.querySelectorAll('[data-suggestion-offset]');
    const suggestionFrameList=$('suggestion-frame-list');
    const suggestionFrameTriggers=[$('suggestion-frame-name'),$('suggestion-frame-toggle')];
    function setSuggestionFrameList(open){
        suggestionFrameList.hidden=!open;
        suggestionFrameTriggers.forEach(button=>button.setAttribute('aria-expanded',String(open)));
    }
    function seekSuggestion(delta){
        const index=Math.max(0,Math.min(suggestionIndex+delta,suggestionRows.length-1));
        if(index!==suggestionIndex)void showSuggestion(index);
    }
    for(const button of suggestionNavButtons)button.onclick=()=>seekSuggestion(Number(button.dataset.suggestionOffset));
    $('suggestion-image-retry').onclick=()=>{
        suggestionFrames.delete(suggestionRows[suggestionIndex].image_id);
        void showSuggestion(suggestionIndex);
    };
    for(const trigger of suggestionFrameTriggers)trigger.onclick=()=>setSuggestionFrameList(suggestionFrameList.hidden);
    $('suggestions-dialog').addEventListener('click',event=>{
        if(!event.target.closest('.suggestion-frame-combo'))setSuggestionFrameList(false);
    });
    $('suggestions-dialog').addEventListener('keydown',event=>{
        if(event.key==='Escape'&&!suggestionFrameList.hidden){
            event.preventDefault();setSuggestionFrameList(false);suggestionFrameTriggers[0].focus();
        }
    });
    $('suggestion-frame-select').onchange=event=>selectSuggestion(suggestionRows[suggestionIndex],event.target.checked);
    $('suggestion-select-all').onclick=()=>{selectedSuggestions=new Set(suggestionRows.map(row=>row.image_id));updateSuggestionSelection();};
    $('suggestion-clear-all').onclick=()=>{selectedSuggestions.clear();updateSuggestionSelection();};
    $('suggestion-zoom-in').onclick=()=>suggestionViewport?.zoom(1.4);
    $('suggestion-zoom-out').onclick=()=>suggestionViewport?.zoom(1/1.4);
    $('suggestion-zoom-reset').onclick=()=>suggestionViewport?.reset();
    $('suggestions-dialog').addEventListener('close',()=>{
        suggestionPreviewEpoch++;
        suggestionFrames.clear();
        setSuggestionFrameList(false);
        clearSuggestionImages();
        $('suggestion-preview').removeAttribute('aria-busy');
        $('suggestion-preview').querySelector('.suggestion-image-grid').inert=false;
    });
    async function previewSuggestions(scope){if(!S.dsId)throw Error('Mở bộ dữ liệu trước.');
        if(!(await dirtyAllowed()))return;
        const ids=reviewItems().filter(item=>suggestionEligible(item)&&
            (scope==='all'||(scope==='filtered'?S.order.includes(item.image_id):item.image_id===S.cur?.image_id)))
            .map(item=>item.image_id);
        if(!ids.length)throw Error('Không có ảnh trong phạm vi đang chọn.');
        const key=contextKey(),ds=S.dsId;
        const plan=await api('/m31/ace/ds/'+ds+'/suggestions',json('POST',{...processBody(),image_ids:ids,preserve_reviewed:true}));
        if(key!==contextKey())throw Error('Nguồn dữ liệu đã đổi; mở bản xem trước lại.');
        S.suggestionPlan=plan;S.suggestionContext=key;
        const summary=$('suggestions-summary');summary.replaceChildren();
        for(const [k,label] of [['keep','Giữ'],['edit_boxes','Sửa'],['exclude','Bỏ khỏi nháp'],['add','Thêm'],['sent','Box sẽ gửi']]){
            const card=el('div',null,{class:'suggestion-stat','data-metric':k});card.append(el('strong',plan.counts[k]),el('span',label));summary.appendChild(card);}
        suggestionRows=plan.items.filter(row=>row.status==='ready');
        selectedSuggestions=new Set(suggestionRows.map(row=>row.image_id));
        $('suggestion-preview').hidden=!suggestionRows.length;
        suggestionFrameList.replaceChildren(...suggestionRows.map((row,index)=>
            el('button',(index+1)+' · '+row.file_name,{type:'button',onclick:()=>{
                setSuggestionFrameList(false);suggestionFrameTriggers[0].focus();void showSuggestion(index);
            }})));
        const unavailable=plan.items.filter(row=>row.status!=='ready');
        $('suggestions-unavailable').hidden=!unavailable.length;
        $('suggestions-unavailable-list').replaceChildren(...unavailable.map(row=>
            el('li',row.file_name+' · '+row.reason)));
        updateSuggestionSelection();
        $('suggestions-note').classList.remove('err');
        $('btn-approve-suggestions').disabled=!plan.ready_images;
        $('suggestions-dialog').showModal();
        if(suggestionRows.length)void showSuggestion(Math.max(0,suggestionRows.findIndex(row=>row.image_id===S.cur?.image_id)));
    }
    async function approveSuggestions(){const plan=S.suggestionPlan;
        if(!plan||!selectedSuggestions.size||S.suggestionContext!==contextKey())throw Error('Bản xem trước không còn đúng nguồn dữ liệu.');
        const accepted=await window.acvConfirm('Áp dụng gợi ý của bộ chấm và lưu bản nháp cho '+selectedSuggestions.size+' ảnh đã chọn?',{
            title:'Áp dụng gợi ý của bộ chấm',okText:'Áp dụng và lưu',safeFocus:true,
        });
        if(!accepted)return;
        const r=await api('/m31/ace/ds/'+S.dsId+'/suggestions/approve',json('POST',{plan_id:plan.plan_id,confirm:true,image_ids:[...selectedSuggestions]}));
        $('suggestions-dialog').close();S.suggestionPlan=null;invalidatePlan();
        document.querySelector('input[name=view][value=draft]').checked=true;
        await reloadSummary();if(S.cur)await openImage(S.cur.image_id,true);
        message('Đã đồng ý và lưu '+r.saved+'/'+r.requested+' ảnh theo gợi ý của bộ chấm. Chưa gửi CVAT.'+(r.saved<r.requested?' Có ảnh chưa lưu được; kiểm tra và duyệt lại.':''),r.saved<r.requested);
    }
    function baseScopeIds(){
        const scope=$('scope').value;
        return reviewItems().filter(item=>resultFor(item)?.draft_saved&&(
            scope==='reviewed'||(scope==='filtered'?S.order.includes(item.image_id):S.cur?.image_id===item.image_id)))
            .map(item=>item.image_id);
    }
    function scopeIds(){return baseScopeIds().filter(id=>!S.omittedTransfer.has(id));}
    function renderTransferScope(){
        const host=$('transfer-scope'),items=reviewItems(),approved=items.filter(item=>resultFor(item)?.draft_saved).length;
        $('transfer-dataset-title').textContent=S.summary?.dataset?.name || 'Chưa chọn bộ dữ liệu';
        $('approval-summary').textContent=(S.summary?approved+'/'+items.length:'—')+' ảnh đã duyệt';
        $('transfer-empty').hidden=approved>0;
        $('transfer-empty-label').textContent=S.summary?'Lưu bản nháp ở tab Đánh giá & duyệt để chọn ảnh gửi.':'Mở bộ dữ liệu để chọn ảnh đã duyệt.';
        $('btn-transfer-import').hidden=Boolean(S.summary);
        $('btn-back-review').hidden=!S.summary;
        $('transfer-selection').hidden=!approved;
        host.replaceChildren();
        refreshApplyButton();
        if(!approved)return;
        const ids=baseScopeIds();host.appendChild(el('h3','Chọn ảnh gửi · '+scopeIds().length+'/'+ids.length));
        for(const iid of ids){const it=S.summary.items.find(i=>i.image_id===iid),r=it.sources[source()];
            const row=el('div',null,{class:'transfer-scope-row'}),label=el('label'),check=el('input',null,{type:'checkbox','aria-label':'Gửi ảnh '+it.file_name});
            check.checked=!S.omittedTransfer.has(iid);check.disabled=S.busy;
            check.addEventListener('change',()=>{if(check.checked)S.omittedTransfer.delete(iid);else S.omittedTransfer.add(iid);invalidatePlan();renderTransferScope();});
            label.append(check,el('span',it.file_name));row.append(label,el('small',(r.chosen_route || '')+' · '+r.n_sent+' box trong nháp'));
            row.appendChild(el('button','Xem nháp',{type:'button',onclick:()=>{if(S.busy)return;openImage(iid).then(opened=>{if(opened!==false){goStep('review');selectReviewSection('draft');}}).catch(report);}}));host.appendChild(row);}
        if(!ids.length)host.appendChild(el('p','Phạm vi này chưa có ảnh đã duyệt.',{class:'helper'}));}
    function cvatTarget(){const mode=document.querySelector('input[name="target"]:checked').value;
        return mode==='existing_job'?{mode,job_id:Number($('job-id').value)}:{mode,task_name:$('task-name').value.trim(),project_id:$('project-id').value?Number($('project-id').value):null};}
    function cvatSettings(){return {cvat_url:$('cvat-url').value.trim(),organization:$('cvat-org').value.trim() || null};}
    function cvatHeaders(){const token=$('cvat-token').value.trim();if(!token)throw Error('Nhập token của đúng máy chủ CVAT đã chọn. Token không được lưu lại.');return {'X-CVAT-Token':token,'X-CVAT-Auth-Type':$('cvat-auth-type').value};}
    function syncCvatAddress(){const value=$('cvat-url').value.trim().replace(/\/+$/,'');S.cvatAddress=value;
        try{const url=new URL(value);$('cvat-environment').value=url.origin==='https://app.cvat.ai'?'online':
            ['localhost','127.0.0.1','[::1]'].includes(url.hostname)?'local':'custom';
            $('cvat-token-help').href=['http:','https:'].includes(url.protocol)&&!url.username&&!url.password?value:'#';
        }catch{$('cvat-environment').value='custom';$('cvat-token-help').href='#';}}
    function connectionText(r){return 'Đã kết nối '+r.cvat_url+' · tài khoản '+r.username+' · '+r.auth_scheme+
        (r.organization?' · organization '+r.organization:'')+(r.read_only===true?' · Token CHỈ ĐỌC, cần Read/Write để gửi.':
        r.read_only===false?' · Token cho phép ghi; quyền còn phụ thuộc Job/Project.':' · Chưa xác minh được quyền ghi của token.')+
        (r.job?' Job #'+r.job.job_id+' · '+r.job.n_frames+' ảnh · '+r.job.labels.length+' lớp.':'')+' Chưa tạo Task hay gửi nhãn.';}
    async function checkCvat(){const target=cvatTarget();if(target.mode==='existing_job'&&!target.job_id)delete target.mode;
        const r=await api('/m31/ace/cvat/connect',json('POST',{...cvatSettings(),target},cvatHeaders()));
        $('cvat-connection').textContent=connectionText(r);
        message('Đã kết nối CVAT.');}
    function requireTransferDestination(){if(($('cvat-url').value.trim().replace(/\/+$/,''))!==S.transfer.cvat_url.replace(/\/+$/,'') ||
            ($('cvat-org').value.trim() || null)!==(S.transfer.organization || null))
        throw Error('Chọn lại đúng máy chủ CVAT và organization của lần gửi trước khi đối soát/hoàn tác.');}
    function planSignature(){return JSON.stringify([contextKey(),cvatSettings(),$('cvat-auth-type').value,S.cvatAuthRevision,cvatTarget(),scopeIds(),$('skip-existing').checked]);}
    function unresolved(){return S.transfer&&!['verified','undone','failed'].includes(S.transfer.phase);}
    async function makePlan(){if(unresolved())throw Error('Có lần gửi chưa xác định kết quả. Mở Lần gửi gần nhất và chọn Đối soát kết quả gửi.');
        if(S.cur?.draft?.dirty)throw Error('Ảnh đang mở có thay đổi chưa duyệt. Lưu bản nháp trước.');
        const ids=scopeIds();if(!ids.length)throw Error('Chưa có ảnh đã duyệt trong phạm vi chọn.');
        const pending=ids.filter(id=>!S.summary.items.find(i=>i.image_id===id)?.sources[source()]?.draft_saved);
        if(pending.length)throw Error(pending.length+' ảnh chưa duyệt. Duyệt và lưu trước, hoặc chọn Chỉ ảnh đã duyệt.');
        invalidatePlan();const key=planSignature(),ds=S.dsId,url=$('cvat-url').value.trim();
        const plan=await api('/m31/ace/ds/'+ds+'/cvat/plan',json('POST',{...cvatSettings(),...processBody(),image_ids:ids,target:cvatTarget(),skip_existing:$('skip-existing').checked},cvatHeaders()));
        if(key!==planSignature())throw Error('Đích hoặc dữ liệu đã đổi. Kiểm tra bản gửi lại.');
        S.plan=plan;S.planKey=key;S.planReady=plan.ready;localStorage.setItem('ace_app_cvat_url',url);
        if(plan.connection)$('cvat-connection').textContent=connectionText(plan.connection);
        $('plan').dataset.stale='false';
        const host=$('plan');host.replaceChildren();host.appendChild(el('h3',plan.target.mode==='existing_job'?'Job #'+plan.target.job_id:'Task mới: '+plan.target.task_name));
        host.appendChild(el('p',scorerName()+' · '+(plan.vlm_run||pipeline())));
        host.appendChild(el('p',plan.counts.images+' ảnh · '+plan.counts.boxes_to_send+' box mới · '+(plan.counts.boxes_already_present || 0)+' box đã có sẽ bỏ qua · '+plan.counts.images_manual+' ảnh Manual · '+plan.counts.images_blocked+' ảnh bị chặn.'));
        for(const item of plan.items){const row=el('article',null,{class:'transfer-plan-item','data-status':item.status});
            row.append(el('strong',item.file_name+' · '+(item.route || 'Chưa có tuyến')),
                el('p',item.boxes.filter(b=>b.operation!=='skip_existing'&&!b.problem).length+' box mới · '+item.boxes.filter(b=>b.operation==='skip_existing').length+' box đã có'+(item.frame!=null?' · frame '+item.frame:'')));
            for(const p of item.problems)row.appendChild(el('p',p,{class:'err'}));
            const details=el('details');details.appendChild(el('summary','Nhãn sẽ áp dụng'));
            for(const b of item.boxes)details.appendChild(el('div',(b.problem?'Bị chặn':b.operation==='skip_existing'?'Đã có · giữ nguyên':'Thêm')+' · '+b.class_name+' · ['+b.xyxy.map(value).join(', ')+']'));
            row.appendChild(details);host.appendChild(row);}
        host.appendChild(el('p',plan.ready?'Bản gửi hợp lệ. Kiểm tra nội dung trước khi xác nhận gửi.':'Còn mục bị chặn; sửa và kiểm tra lại.',{class:plan.ready?'note':'err'}));refreshApplyButton();}
    function refreshApplyButton(){
        const ready=S.planReady&&S.planKey===planSignature()&&!unresolved();
        $('btn-apply').closest('.transfer-confirm').hidden=!ready;
        $('btn-apply').disabled=S.busy||!ready;
        const reason=unresolved()?'Đối soát lần gửi gần nhất trước khi gửi tiếp.':
            S.cur?.draft?.dirty?'Lưu bản nháp đang chỉnh sửa trước khi xem bản gửi.':
            !scopeIds().length?'Chọn ít nhất một ảnh đã duyệt.':'';
        $('btn-plan').disabled=S.busy||Boolean(reason);
        $('transfer-prerequisite').hidden=!reason;
        $('transfer-prerequisite').textContent=reason;
    }
    function persistTransfer(){if(S.transfer)localStorage.setItem('ace_web_transfer_'+S.transfer.dataset_id,JSON.stringify(S.transfer));}
    function refreshJournalButtons(){const phase=S.journal?.phase;
        $('transfer-journal').hidden=!S.transfer;
        $('btn-reconcile').hidden=!unresolved();
        $('btn-reconcile').disabled=S.busy||!S.transfer;
        $('btn-undo').hidden=phase!=='verified'||!S.journal?.created?.length;
        $('btn-undo').disabled=S.busy||$('btn-undo').hidden;
        $('transfer-journal-actions').hidden=$('btn-reconcile').hidden&&$('btn-undo').hidden;}
    function showJournal(j){S.journal=j;if(S.transfer){S.transfer.phase=j.phase;persistTransfer();}const host=$('apply-status');host.replaceChildren();
        const phase={intent:'Đang chuẩn bị bản gửi',task_created:'Đã tạo Task · đang tải ảnh',processing_images:'CVAT đang xử lý ảnh',pending:'Đang gửi và đọc lại nhãn',
            verified:'✓ Đã gửi và đọc lại xác minh',undone:'Đã hoàn tác',undo_pending:'Đang hoàn tác',undo_unknown:'Chưa xác định hoàn tác — cần đối soát',unknown:'Chưa xác định kết quả — cần đối soát',failed:'Gửi không thành công'}[j.phase] || 'Trạng thái: '+j.phase;
        host.appendChild(el('strong',phase));if(j.message)host.appendChild(el('p',j.message));
        if(j.counts)host.appendChild(el('p',j.counts.verified_new+' box mới đã xác minh · '+j.counts.already_present+' box có sẵn được giữ nguyên.'));
        const task=j.task_id || j.target?.task_id,job=j.target?.job_id || j.job_ids?.[0];
        if(task){const link=el('a',job?'Mở Job #'+job+' trên CVAT ↗':'Mở Task #'+task+' trên CVAT ↗',{href:(S.transfer?.cvat_url || $('cvat-url').value).replace(/\/$/,'')+'/tasks/'+task+(job?'/jobs/'+job:''),target:'_blank',rel:'noopener noreferrer'});host.appendChild(link);}
        refreshApplyButton();refreshJournalButtons();}
    async function applyPlan(){if(!S.planReady||!S.plan||S.planKey!==planSignature()||unresolved())throw Error('Xem trước bản gửi hiện tại trước khi xác nhận.');
        const p=S.plan,where=p.target.mode==='existing_job'?'Job #'+p.target.job_id:'Task mới “'+p.target.task_name+'”';
        if(!(await window.acvConfirm('Gửi '+p.counts.images+' ảnh · '+p.counts.boxes_to_send+' box đã duyệt sang '+where+' trên '+p.cvat_url+'? Annotation đã có được giữ nguyên.', { title: 'Gửi nhãn sang CVAT', okText: 'Gửi sang CVAT' })))return;
        if(!S.planReady||S.planKey!==planSignature()||unresolved())throw Error('Đích hoặc dữ liệu đã đổi. Xem trước bản gửi lại.');
        S.transfer={dataset_id:S.dsId,plan_id:p.plan_id,cvat_url:p.cvat_url,organization:p.organization || null,phase:'pending'};persistTransfer();S.planReady=false;
        showJournal({phase:'intent',message:'Đã nhận xác nhận. Đang chuẩn bị gửi đúng bản nháp đã duyệt.',target:p.target});
        let polling=false,finished=false;const timer=setInterval(async()=>{if(polling||finished)return;polling=true;
            try{const j=await api('/m31/ace/ds/'+S.dsId+'/cvat/journal/'+p.plan_id);if(!finished&&S.transfer?.plan_id===p.plan_id)showJournal(j);}catch{}finally{polling=false;}},1500);
        try{const j=await api('/m31/ace/ds/'+S.dsId+'/cvat/apply',json('POST',{cvat_url:p.cvat_url,organization:p.organization || null,plan_id:p.plan_id,confirm:true},cvatHeaders()));showJournal(j);transferFeedback(j,'apply');}
        catch(error){try{const journal=await api('/m31/ace/ds/'+S.dsId+'/cvat/journal/'+p.plan_id);showJournal(journal);
            transferFeedback(journal,'apply');
            if(journal.phase==='verified')return;
            if(['failed','unknown'].includes(journal.phase))error.reported=true;}
            catch{showJournal({phase:error.status>=400&&error.status<500?'failed':'unknown',message:error.status>=400&&error.status<500?
                'Yêu cầu bị từ chối trước khi ghi. Sửa nguyên nhân và kiểm tra bản gửi lại.':'Mất phản hồi sau yêu cầu gửi. Chọn Đối soát kết quả gửi.'});}throw error;}
        finally{finished=true;clearInterval(timer);}}
    async function reconcile(){if(!S.transfer)throw Error('Chưa có lần gửi cần kiểm tra.');
        requireTransferDestination();const prior=S.transfer.phase;
        const journal=await api('/m31/ace/ds/'+S.transfer.dataset_id+'/cvat/reconcile',json('POST',{cvat_url:S.transfer.cvat_url,organization:S.transfer.organization || null,plan_id:S.transfer.plan_id},cvatHeaders()));
        showJournal(journal);if(prior!=='verified')transferFeedback(journal,'reconcile');}
    function transferFeedback(journal, stage){
        const feature={apply:'Gửi sang CVAT',reconcile:'Đối soát CVAT',undo:'Hoàn tác CVAT'}[stage];
        const context=feedbackContext({feature, stage:journal.error_stage || stage, outcome:journal.phase,
            task_id:journal.task_id || journal.target?.task_id || ''});
        if(journal.error_code || ['failed','unknown','undo_unknown'].includes(journal.phase)){
            window.acvStudioFeedback?.detected({
            ...context, error_code:journal.error_code || (journal.phase.includes('unknown')?'CVAT_RESULT_UNKNOWN':'CVAT_TRANSFER_FAILED'),
            detail:journal.message || journal.events?.at(-1)?.message || 'Không xác minh được lần gửi CVAT.',
            });
        }else if(journal.phase==='verified'){
            message('Đã xác minh nhãn gửi sang CVAT.');
            if(stage!=='undo'&&S.summary?.items.some(item=>item.sources[source()]?.scored))window.acvStudioFeedback?.offer(context);
        }else if(journal.phase==='undone'){
            message('Đã hoàn tác lần gửi CVAT.');
        }
    }
    async function undo(){if(!S.transfer)throw Error('Chưa có lần gửi để hoàn tác.');
        requireTransferDestination();
        if(!(await window.acvConfirm('Chỉ xóa các shape do lần gửi này tạo và còn nguyên. Task và annotation khác được giữ. Tiếp tục?', { title: 'Hoàn tác lần gửi CVAT', okText: 'Tiếp tục xoá', danger: true })))return;
        const journal=await api('/m31/ace/ds/'+S.transfer.dataset_id+'/cvat/undo',json('POST',{cvat_url:S.transfer.cvat_url,organization:S.transfer.organization || null,plan_id:S.transfer.plan_id},cvatHeaders()));
        showJournal(journal);transferFeedback(journal,'undo');}
    function resetScoringForm(){
        $('source').value=source();
        $('scoring-method').value=scorerOption(scoringChoice);
        $('prelabel-pipeline').value=selectedMethod()==='vlm'?defaultPipeline:pipeline();
        syncSessions(scoringChoice[4]);
        syncPipeline();
    }
    async function saveScoringConfig(choice){
        try{
            if(!(await dirtyAllowed()))return;
            if(choice[1]==='vlm'&&!choice[4]){
                const state=await statusFor(choice[3]);
                if(!state.run)throw Error(state.error||'Cấu hình không hợp lệ.');
                choice[4]=state.run;
            }
            stopFramePlayback();
            S.pageEpoch++;
            prefetchedReviewItems.clear();
            $('frame-name').removeAttribute('aria-busy');
            const cur=S.cur;
            const [summary,item]=await Promise.all([
                String(summaryQuery(choice))===String(summaryQuery())?S.summary:
                    api('/m31/ace/ds/'+S.dsId+'?'+summaryQuery(choice)),
                cur?api(reviewItemUrl(cur.image_id,choice)):null,
            ]);
            scoringChoice=choice;
            S.summary=summary;
            invalidatePlan();
            if(cur){
                const result=matchingResult(item);
                Object.assign(cur,{item,result,draft:result?logic.draftFromServer(result):null,
                    active:null,saveIssue:null,seenMissing:new Set(),reviewScroll:{}});
                if(cur.reviewSection==='missing'&&!result)cur.reviewSection='draft';
            }
            renderDataset();
            if(!cur&&S.order.length)await openImage(S.order[0],true);
            rememberReview();
            message('Đã lưu cấu hình chấm điểm.');
        }finally{resetScoringForm();}
    }
    const studioMenus=[...document.querySelectorAll('[data-studio-menu]')];
    function closeStudioMenus(except){
        for(const menu of studioMenus)if(menu!==except)menu.open=false;
    }
    function fitStudioMenu(menu){
        if(!menu.open)return;
        const panel=menu.querySelector('.studio-menu-panel');
        panel.style.removeProperty('--menu-offset');
        const {left,right}=panel.getBoundingClientRect(),width=document.documentElement.clientWidth;
        const shift=left<8?8-left:right>width-8?width-8-right:0;
        if(shift)panel.style.setProperty('--menu-offset',shift+'px');
    }
    for(const menu of studioMenus){
        const summary=menu.querySelector('summary');
        summary.addEventListener('click',()=>closeStudioMenus(menu));
        menu.addEventListener('toggle',()=>fitStudioMenu(menu));
        menu.addEventListener('click',event=>{
            if(menu.open&&event.target.closest('button')){menu.open=false;summary.focus();}
        });
        menu.addEventListener('keydown',event=>{
            if(event.key==='Escape'&&menu.open){event.preventDefault();menu.open=false;summary.focus();}
        });
    }
    document.addEventListener('click',event=>{if(!event.target.closest('[data-studio-menu]'))closeStudioMenus();},true);
    window.addEventListener('resize',()=>studioMenus.forEach(fitStudioMenu));
    function scoringConfigTip(){
        if(!S.dsId)return 'Mở một bộ dữ liệu để xem cấu hình chấm điểm đang dùng.';
        const [labelSource,method,configuredPipeline]=scoringChoice;
        const roles=S.preflight?.prelabel_roles;
        const evaluator=roles?.evaluator;
        const label=value=>value?.status==='ok'?'Sẵn sàng':'Chưa sẵn sàng';
        const config=['Cấu hình: '+S.profile];
        if(method==='vlm')return scorerName();
        if(labelSource==='annotation'){
            config.push('Nguồn nhãn: XML có sẵn',
                'Model đánh giá: '+(evaluator?.name||METHODS[method]||'PAL5')+' · '+label(evaluator));
        }else{
            config.push('Nguồn nhãn: Pre-label');
            if(configuredPipeline==='yolo11s_pal5'){
                config.push('Model tạo nhãn: '+(roles?.generator?.name||'YOLO11s')+' · '+label(roles?.generator),
                    'Model đánh giá: '+(evaluator?.name||'PAL5')+' · '+label(evaluator));
            }else if(configuredPipeline==='pal5_prelabel'){
                config.push('Model tạo nhãn: '+(evaluator?.name||'PAL5')+' · '+label(evaluator),'Chế độ chỉ tạo nhãn.');
            }else{
                config.push('Model tạo nhãn: PAL vòng 5','Phương pháp chấm: '+(METHODS[method]||method));
            }
        }
        return config.join('\n');
    }
    const scoringConfigMenu=$('scoring-config-menu'), saveScoringConfigBtn=$('btn-save-scoring-config');
    if(scoringConfigMenu && saveScoringConfigBtn){
        for(const id of ['source','prelabel-pipeline'])$(id).addEventListener('change',syncPipeline);
        $('scoring-method').addEventListener('change',()=>{
            syncPipeline();syncSessions();
            if(formVlm())void showVlmStatus();
        });
        saveScoringConfigBtn.addEventListener('click',()=>{
            scoringConfigMenu.open=false;
            if(S.busy||scoringJob||submittingScore){resetScoringForm();return;}
            const choice=formVlm()?[$('source').value,'vlm','yolo11s_vlm',formProfile(),$('vlm-run').value]:
                [$('source').value,'annotation',$('prelabel-pipeline').value];
            if(!S.dsId||choice.every((value,index)=>value===scoringChoice[index]))return;
            run(()=>saveScoringConfig(choice),'Lưu cấu hình chấm điểm');
        });
        scoringConfigMenu.querySelector('summary').addEventListener('click',()=>{
            resetScoringForm();
            if(!scoringConfigMenu.open&&formVlm())void showVlmStatus();
        });
        document.addEventListener('click',event=>{
            if(!scoringConfigMenu.open)return;
            if(scoringConfigMenu.contains(event.target))return;
            resetScoringForm();
            scoringConfigMenu.open=false;
        });
    }
    history.replaceState({...history.state,studioStep:S.step},'');
    async function navigateStudio(step,historyOptions={}){
        if(step===S.step)return true;
        if(step==='import'&&(S.step==='review'||S.step==='transfer')){
            if(!historyOptions.fromHistory)return false;
            step='datasets';
            history.replaceState({...history.state,studioStep:step},'');
        }
        if(S.step==='review'&&step==='datasets'&&S.cur?.draft?.dirty){
            if(!await dirtyAllowed())return false;
            if(S.cur.draft.dirty)S.cur.draft=logic.draftFromServer(S.cur.result);
        }
        if(S.step==='import'&&step==='review'&&intakeStage==='saved')
            return advanceIntake(historyOptions);
        if(S.step==='import'&&(pendingIntakeId||chosenFiles.length||intakeStage==='check')){
            return cancelIntake(step,historyOptions);
        }
        if(step==='import'&&reviewSessionId&&savedIntake?.dataset_id!==reviewSessionId){
            message('Đang tải thông tin bộ dữ liệu…',false,{persist:true});
            setSavedIntake(await api(DS_API+'/'+reviewSessionId+'/inputs'));
            message('');
        }
        goStep(step,historyOptions);
        return true;
    }
    window.acvNavigateStudio=step=>run(()=>navigateStudio(step),'Chuyển bước');
    $('studio-step-toggle').addEventListener('click',()=>window.acvNavigateStudio('datasets'));
    function previousWorkflowStep(){
        if(S.step==='review'&&S.dsId)return 'import';
        if(S.step==='transfer'&&S.dsId)return 'review';
    }
    async function confirmPreviousWorkflowStep(step,{fromHistory=false}={}){
        const stepName=step==='import'?'Bước 1 · Nhập dữ liệu':'Bước 2 · Đánh giá & duyệt';
        const confirmed=await window.acvConfirm('Bạn có muốn quay về '+stepName+'?',{
            title:'Quay về bước trước',okText:'Quay về',safeFocus:true,
        });
        if(!confirmed)return false;
        if(step==='import'&&savedIntake?.dataset_id!==S.dsId){
            setSavedIntake(await api(DS_API+'/'+encodeURIComponent(S.dsId)+'/inputs'));
        }
        goStep(step,{fromHistory});
        return true;
    }
    document.addEventListener('keydown',event=>{
        const step=previousWorkflowStep();
        if(!step||event.key!=='ArrowLeft'||!event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return;
        event.preventDefault();
        if(event.repeat||S.busy||document.querySelector('dialog[open]'))return;
        if(history.state?.studioPreviousStep===step)history.back();
        else void run(()=>confirmPreviousWorkflowStep(step),'Quay về bước trước');
    });
    window.addEventListener('popstate',event=>{
        const step=event.state?.studioStep;
        if(!step||step===S.step)return;
        if(S.busy){
            history.pushState({studioStep:S.step},'');
            return;
        }
        void run(async()=>{
            let moved=false;
            try{
                const previous=previousWorkflowStep();
                if(previous&&(step===previous||step==='datasets'))
                    moved=await confirmPreviousWorkflowStep(previous,{fromHistory:step===previous});
                else moved=await navigateStudio(step,{fromHistory:true});
            }
            finally{if(!moved)history.pushState({studioStep:S.step,studioPreviousStep:step},'');}
        },'Quay lại');
    });
    for(const b of document.querySelectorAll('[data-open-import]'))b.addEventListener('click',()=>run(()=>navigateStudio('datasets'),'Về thư viện'));
    $('btn-transfer').addEventListener('click',()=>goStep('transfer'));$('btn-back-review').addEventListener('click',()=>goStep('review'));
    async function readDroppedFiles(transfer){
        const files=[...transfer.files];
        const entries=[...transfer.items].filter(item=>item.kind==='file').map(item=>item.webkitGetAsEntry?.());
        if(!entries.some(entry=>entry?.isDirectory))return files;
        const selected=[];
        let visited=0;
        async function collect(entry,parent=''){
            if(++visited>10000)throw Error('Thư mục chứa quá nhiều mục.');
            if(entry.name.startsWith('.')||entry.name==='__MACOSX')return;
            if(entry.isFile){
                if(![IMAGE_FILE,LABEL_FILE,ZIP_FILE].some(pattern=>pattern.test(entry.name)))return;
                const file=await new Promise((resolve,reject)=>entry.file(resolve,reject));
                selected.push(parent?new File([file],parent+file.name,{type:file.type,lastModified:file.lastModified}):file);
                if(selected.length>MAX_SELECTED_FILES)throw Error('Mỗi bộ hỗ trợ tối đa 1.000 tệp ảnh và nhãn.');
                return;
            }
            const reader=entry.createReader();
            for(;;){
                const children=await new Promise((resolve,reject)=>reader.readEntries(resolve,reject));
                if(!children.length)break;
                for(const child of children)await collect(child,parent+entry.name+'/');
            }
        }
        for(const entry of entries){
            if(entry)await collect(entry);
        }
        return selected;
    }
    function bindIntakeDrop(zone,choose,{folders=false}={}){
        for(const type of ['dragenter','dragover'])zone.addEventListener(type,e=>{e.preventDefault();zone.classList.add('drag-over');});
        zone.addEventListener('dragleave',()=>zone.classList.remove('drag-over'));
        zone.addEventListener('drop',e=>{
            e.preventDefault();zone.classList.remove('drag-over');
            if(S.busy)return;
            if(folders)void run(async()=>choose(await readDroppedFiles(e.dataTransfer)),'Đọc tệp đã thả');
            else choose([...e.dataTransfer.files]);
        });
    }
    function paintChosenFileArt(files){
        const panel=$('dataset-pick-panel'), art=$('intake-file-art');
        panel.classList.toggle('has-files',files.length>0);
        $('intake-file-name').textContent=files.length?filename(files[0]):'Kéo thả tệp, ZIP hoặc thư mục vào đây';
        const formats=[...new Set(files.map(file=>filename(file).split('.').at(-1).toUpperCase()))];
        $('intake-file-format').textContent=formats.join(' · ');
        art.replaceChildren();
        if(!files.length)return;
        for(let i=0;i<5;i++){
            const format=formats[i%formats.length];
            const tile=el('span',null,{class:'intake-art-file'});
            const icon=/^(JPE?G|PNG|BMP|WEBP)$/.test(format)?'upload-img':format==='ZIP'?'folder-files':'annotation';
            tile.innerHTML=window.acvIcon(icon);
            tile.append(el('small',format));
            tile.style.setProperty('--art-x',(i?12+i*17+Math.random()*8:52)+'%');
            tile.style.setProperty('--art-y',(i?16+Math.random()*62:42)+'%');
            tile.style.setProperty('--art-angle',(Math.random()*36-18)+'deg');
            art.append(tile);
        }
    }
    const queueIntakeFiles=files=>{
        if(!files.length)return;
        chosenFiles=files;
        paintIntake();
        paintChosenFileArt(files);
        cacheIntakeFiles();
    };
    bindIntakeDrop($('dataset-pick-panel'),queueIntakeFiles,{folders:true});
    const annotationInput=$('annotation-files');
    const previewDialog=$('dataset-files-dialog');
    let previewReplaceIndex=null;
    function choosePreviewFiles(mode, index=null){
        if(S.busy)return;
        previewReplaceIndex=index;
        const picker=$('dataset-preview-'+mode);
        if(mode==='files')picker.accept=previewKind==='image'?'.jpg,.jpeg,.png,.bmp,.webp,.zip':annotationInput.accept;
        picker.multiple=index===null;
        picker.click();
    }
    for(const mode of ['files','folder']){
        $('dataset-preview-add-'+mode).onclick=()=>choosePreviewFiles(mode);
        const picker=$('dataset-preview-'+mode);
        picker.onchange=async()=>{
            const files=[...picker.files], index=previewReplaceIndex;
            picker.value='';
            previewReplaceIndex=null;
            if(!files.length)return;
            const kind=previewKind;
            await run(async()=>{
                if(intakeStage==='saved')await editInputs();
                try{
                    await addFiles(kind,files,false,index);
                }catch(error){
                    await window.acvAlert(error.message,{title:kind==='image'?'Không thể thêm ảnh':'Không thể cập nhật nhãn'});
                }
            },kind==='image'?'Thêm ảnh':'Cập nhật tệp nhãn');
            if(previewDialog.open)renderFilePreview();
        };
    }
    $('dataset-preview-select').onclick=()=>{
        previewSelecting=!previewSelecting;
        previewSelection.clear();
        renderFilePreview();
        if(previewSelecting)$('dataset-files-list').querySelector('input')?.focus();
    };
    $('dataset-preview-delete').onclick=()=>removePreviewFiles([...previewSelection]);
    for(const [id,delta] of [['dataset-preview-prev',-1],['dataset-preview-next',1]]){
        $(id).onclick=()=>{
            if(S.busy)return;
            previewPage+=delta;
            renderFilePreview();
            $('dataset-files-list').scrollTop=0;
        };
    }
    function showPreview(kind){
        if(S.busy)return;
        previewKind=kind;
        previewPage=0;
        previewSelection.clear();
        previewSelecting=false;
        renderFilePreview();
        previewDialog.showModal();
        $('dataset-files-list').scrollTop=0;
    }
    let replaceLabels=false;
    function pickLabels(replace=false){
        if(S.busy||intakeStage==='saved'&&!savedIntake.can_edit)return;
        replaceLabels=replace;
        if(previewDialog.open)previewDialog.close();
        annotationInput.click();
    }
    const chooseLabels=files=>{
        const replace=replaceLabels;
        replaceLabels=false;
        void run(async()=>{
            if(intakeStage==='saved'){
                if(!savedIntake.can_edit)return;
                await editInputs();
            }
            await addFiles('annotation',files,replace);
        },'Nhận diện nhãn');
    };
    bindIntakeDrop($('annotation-drop-zone'),chooseLabels);
    $('annotation-drop-zone').onclick=()=>pickLabels();
    annotationInput.addEventListener('change',()=>{
        const files=[...annotationInput.files];annotationInput.value='';
        if(files.length)chooseLabels(files);
    });
    annotationInput.addEventListener('cancel',()=>{replaceLabels=false;});
    for(const kind of ['image','annotation']){
        $(kind==='image'?'dataset-image-card':'dataset-label-card').addEventListener('click',()=>{
            if(S.busy)return;
            if(kind==='annotation'&&labelIssues().length&&(intakeStage!=='saved'||savedIntake.can_edit)){
                pickLabels(true);
                return;
            }
            showPreview(kind);
        });
    }
    previewDialog.addEventListener('close',releasePreviews);
    const browsePanel=$('dataset-pick-panel'), datasetFiles=$('dataset-files');
    const browse=()=>{if(!S.busy)datasetFiles.click();};
    browsePanel.onclick=event=>{if(event.target!==datasetFiles)browse();};
    browsePanel.onkeydown=event=>{
        if(event.key==='Enter'||event.key===' '){event.preventDefault();browse();}
    };
    datasetFiles.onchange=()=>{
        const files=[...datasetFiles.files];
        datasetFiles.value='';
        queueIntakeFiles(files);
    };
    for(const button of document.querySelectorAll('[data-library-filter]')){
        button.onclick=()=>{
            libraryFilter=button.dataset.libraryFilter;
            libraryPage=0;
            document.querySelectorAll('[data-library-filter]').forEach(control=>control.setAttribute('aria-pressed',String(control===button)));
            renderDatasetLibrary({fromTop:true});
        };
    }
    for(const [suffix,amount] of [['prev',-1],['next',1]]){
        $('dataset-library-'+suffix).onclick=()=>{
            libraryPage+=amount;
            renderDatasetLibrary({fromTop:true});
        };
    }
    window.addEventListener('resize',fitDatasetLibrary);
    for(const id of ['btn-create-dataset','btn-create-from-intake']){
        $(id).onclick=()=>{if(!S.busy){
            if(reviewSessionId)rememberReview();
            reviewSessionId=null;
            resetIntake('pick');goStep('import');
        }};
    }
    async function cancelIntake(step='datasets',historyOptions={}){
        const temporary=Boolean(pendingIntakeId)||intakeStage==='check'&&!editSource||chosenFiles.length>0&&!savedIntake;
        const accepted=await window.acvConfirm(temporary?
            'Hủy nạp và xóa bộ dữ liệu tạm này?':
            'Rời Bước 1? Các thay đổi chưa xác nhận sẽ bị bỏ.',{
            title:'Hủy nạp dữ liệu',okText:temporary?'Hủy và xóa':'Rời Bước 1',danger:temporary,safeFocus:true
        });
        if(!accepted)return false;
        if(pendingIntakeId)await api(DS_API+'/'+pendingIntakeId+'/intake',{method:'DELETE'});
        if(previewDialog.open)previewDialog.close();
        resetIntake();
        goStep(step,historyOptions);
        return true;
    }
    async function advanceIntake(historyOptions={}){
        if(intakeStage!=='saved'||!savedIntake)return false;
        const id=savedIntake.dataset_id;
        if(id===reviewSessionId&&id===S.dsId){
            goStep('review',historyOptions);
            return true;
        }
        if(pendingIntakeId===id){
            await api(DS_API+'/'+id+'/intake/finish',{method:'POST'});
            pendingIntakeId=null;
            void refreshDatasetList();
        }
        await openDataset(id,{discardConfirmed:true,...historyOptions});
        return true;
    }
    guard('btn-cancel-intake',()=>cancelIntake());
    $('btn-change-input').onclick=()=>run(async()=>{
        if(!await window.acvConfirm('Bỏ thay đổi và quay lại lựa chọn trước?',{
            title:'Bỏ thay đổi',okText:'Bỏ thay đổi',safeFocus:true
        }))return;
        intakeValidationShown=false;
        if(editSource){
            editSource=null;intakeStage='saved';S.files={image:[],annotation:[]};
        }else{
            chosenFiles=[];paintChosenFileArt([]);intakeStage='pick';S.files={image:[],annotation:[]};
        }
        if(savedIntake&&intakeStage==='saved')$('dataset-name').value=savedIntake.name;
        paintIntake();
    },'Bỏ thay đổi');
    $('btn-edit-images').onclick=()=>showPreview('image');
    $('btn-edit-labels').onclick=()=>showPreview('annotation');
    $('dataset-name').addEventListener('input',syncUploadAction);
    guard('btn-prepare-dataset',()=>addFiles(null,chosenFiles));
    guard('btn-review-dataset',advanceIntake);
    $('dataset-name-form').addEventListener('submit',event=>{event.preventDefault();void run(upload,'Lưu bộ dữ liệu');});
    guard('btn-check-models',preflight);
    async function exportResult(part){
        if(!S.dsId)throw Error('Mở bộ dữ liệu trước.');
        if(part==='draft'&&S.cur?.draft?.dirty)throw Error('Lưu bản nháp đã duyệt trước khi xuất.');
        const query=new URLSearchParams({...processBody(),part});
        const r=await fetch('/m31/ace/ds/'+S.dsId+'/export?'+query);
        if(!r.ok){const body=await r.json();throw Error(body.detail?.message || 'Không xuất được dữ liệu.');}
        const url=URL.createObjectURL(await r.blob()),a=el('a',null,{href:url,download:r.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || 'ace_export'});
        a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }
    for(const button of document.querySelectorAll('[data-export-part]')){
        button.addEventListener('click',()=>run(()=>exportResult(button.dataset.exportPart),'Xuất kết quả'));
    }
    for(const button of document.querySelectorAll('[data-class-export]')){
        button.addEventListener('click',()=>{
            const report=activeClassReport();
            if(report&&report.status!=='not_applicable')global.AutoCVATClassReport.download(report,button.dataset.classExport);
        });
    }
    guard('btn-process',()=>enqueueScoring('current'));guard('btn-process-pending',()=>enqueueScoring('pending'));
    guard('btn-process-all',()=>enqueueScoring('all'));guard('btn-save-draft',saveDraft);
    guard('btn-suggestions',()=>previewSuggestions('current'));guard('btn-batch-suggestions',()=>previewSuggestions('filtered'));
    guard('btn-all-suggestions',()=>previewSuggestions('all'));
    guard('btn-approve-suggestions',approveSuggestions);guard('btn-check-cvat',checkCvat);
    const reportDialog=$('studio-report-dialog');
    const reportSections=reportDialog.querySelectorAll(':scope > section');
    for(const button of document.querySelectorAll('[data-studio-report]')){
        button.addEventListener('click',()=>{
            const sectionId='studio-report-content-'+button.dataset.studioReport;
            for(const section of reportSections)section.hidden=section.id!==sectionId;
            $('studio-report-dialog-title').textContent=button.getAttribute('aria-label')||button.textContent.trim();
            reportDialog.showModal();
            reportDialog.scrollTop=0;
        });
    }
    $('btn-close-suggestions').addEventListener('click',()=>{if(!S.busy)$('suggestions-dialog').close();});
    $('suggestions-dialog').addEventListener('cancel',e=>{if(S.busy)e.preventDefault();});
    guard('btn-save-next',async()=>{const next=nextReviewImage();if(await saveDraft()&&next)await openImage(next,true);});
    guard('btn-plan',makePlan);guard('btn-apply',applyPlan);guard('btn-reconcile',reconcile);guard('btn-undo',undo);
    $('btn-stop').addEventListener('click',stopScoring);
    guard('btn-resume-queue',()=>followScoring());
    for(const id of ['filter','image-search','route-filter','class-filter','hint-filter','image-sort'])$(id).addEventListener(id==='image-search'?'input':'change',()=>{renderDataset();invalidatePlan();if(S.cur)renderImage();});
    $('box-filter').addEventListener('change',()=>{
        const cur=S.cur;
        if(!cur?.result)return;
        cur.lastBoxChoice=null;
        renderBoxes();
        if(cur.active&&!$('boxes').querySelector('[data-box-id="'+CSS.escape(cur.active)+'"]')){
            cur.active=null;cur.view=cur.preFocusView??null;cur.preFocusView=null;
            renderOverlay();
        }
        rememberReview();
    });
    $('btn-next-review').addEventListener('click',()=>{if(S.busy)return;
        const id=nextReviewImage(true);
        if(id)openImage(id).catch(report);else message('Các ảnh trong bộ lọc đã được duyệt.');});
    $('btn-next-box').addEventListener('click',()=>{if(S.busy||!S.cur?.result)return;
        const cur=S.cur,{width,height}=cur.item.image;
        const items=logic.reviewBoxItems(cur.result,cur.draft,$('box-filter').value);
        const active=items.findIndex(({box})=>box.box_id===cur.active);
        const eligible=items.filter(({box,needsReview,matches})=>
            matches&&needsReview&&previewRegionValid(cur.draft.edits[box.box_id]?.xyxy||box.xyxy,width,height));
        const next=eligible.find(item=>item.index>active)||eligible[0];
        if(!next)return;
        const b=next.box;
        focusBox(b.box_id,cur.draft.edits[b.box_id]?.xyxy||b.xyxy);
        $('boxes').querySelector('[data-box-id="'+CSS.escape(b.box_id)+'"]')?.scrollIntoView({block:'nearest'});
    });
    $('btn-review-pending').addEventListener('click',()=>{if(S.busy||!S.cur?.result)return;
        const id=logic.pendingRepairs(S.cur.result,S.cur.draft)[0];if(!id)return;
        $('box-filter').value='';selectReviewSection('draft');focusBox(id);
        const row=[...document.querySelectorAll('#boxes [data-box-id]')].find(n=>n.dataset.boxId===id);
        row?.scrollIntoView({block:'center'});row?.querySelector('button')?.focus({preventScroll:true});});
    for(const b of document.querySelectorAll('#route-cards [data-route]'))b.addEventListener('click',()=>{
        if(S.busy||!S.cur?.draft)return;
        logic.setRoute(S.cur.result.decision,S.cur.draft,b.dataset.route);
        touch();
        queueControlTip(b);
    });
    $('route').addEventListener('change',()=>{if(S.cur&&!S.busy){logic.setRoute(S.cur.result.decision,S.cur.draft,$('route').value);touch();}});
    guard('btn-reset-all-drafts',async()=>{
        if(!S.dsId||!S.cur?.result)return;
        if(!await window.acvConfirm('Khôi phục gợi ý cho toàn bộ ảnh theo cấu hình đang dùng? Các bản nháp đã lưu và thay đổi chưa lưu của bộ này sẽ bị bỏ.',{
            title:'Khôi phục tất cả',okText:'Khôi phục tất cả',danger:true,safeFocus:true
        }))return;
        const result=await api(DS_API+'/'+S.dsId+'/suggestions/reset',json('POST',{...processBody(),confirm:true}));
        invalidatePlan();S.suggestionPlan=null;
        await reloadSummary();
        await openImage(S.cur.image_id,true);
        message('Đã khôi phục gợi ý cho cả bộ · Xóa '+result.reset+' bản nháp đã lưu.');
    });
    $('btn-reset-draft').addEventListener('click',()=>run(async()=>{if(!S.cur?.result)return;
        if(!(await window.acvConfirm('Bỏ các thay đổi trong bản nháp ảnh này và khôi phục gợi ý? Nhãn gốc vẫn được giữ.', { title: 'Khôi phục gợi ý', okText: 'Khôi phục', danger: true })))return;
        const result=S.cur.result;
        const params=new URLSearchParams({source:source(),result_id:result.result_id,expected_draft_digest:result.draft?.draft_digest || ''});
        await api('/m31/ace/ds/'+S.dsId+'/item/'+encodeURIComponent(S.cur.image_id)+'/draft?'+params,{method:'DELETE'});
        invalidatePlan();await openImage(S.cur.image_id,true);await reloadSummary();}));
    for(const button of document.querySelectorAll('[data-review-section]'))
        button.addEventListener('click',()=>selectReviewSection(button.dataset.reviewSection));
    $('viewer-split').addEventListener('click',event=>{
        const button=event.currentTarget;
        button.setAttribute('aria-pressed',String(button.getAttribute('aria-pressed')!=='true'));
        renderOverlay();
    });
    for(const n of document.querySelectorAll('input[name="view"]'))n.addEventListener('click',()=>{
        $('viewer-split').setAttribute('aria-pressed','false');
        selectReviewSection(viewMode());
    });
    for(const id of ['show-labels','focus-only','show-excluded'])$(id).addEventListener('change',renderOverlay);
    $('clear-focus').addEventListener('click',()=>{
        const cur=S.cur;
        if(!cur?.active)return;
        cur.active=null;cur.view=cur.preFocusView??null;cur.preFocusView=null;
        renderOverlay();
    });
    const viewerOptions=$('viewer-options');
    document.addEventListener('click',event=>{if(!viewerOptions.contains(event.target))viewerOptions.open=false;});
    viewerOptions.addEventListener('keydown',event=>{
        if(event.key==='Escape'&&viewerOptions.open){
            event.preventDefault();
            viewerOptions.open=false;
            viewerOptions.querySelector('summary').focus();
        }
    });
    $('zoom-in').addEventListener('click',()=>S.cur?.viewport?.zoom(1.4));$('zoom-out').addEventListener('click',()=>S.cur?.viewport?.zoom(1/1.4));
    $('zoom-reset').addEventListener('click',()=>{if(S.cur){S.cur.active=null;S.cur.view=null;renderOverlay();}});
    function targetFields(){const isNew=cvatTarget().mode==='new_task';$('job-id-field').hidden=isNew;$('task-name-field').hidden=!isNew;$('project-id-field').hidden=!isNew;
        $('cvat-connection').textContent='';invalidatePlan();}
    for(const n of document.querySelectorAll('input[name="target"]'))n.addEventListener('change',targetFields);
    $('cvat-environment').addEventListener('change',()=>{if(S.busy)return;
        const preset=$('cvat-environment').value;$('cvat-url').value=preset==='online'?'https://app.cvat.ai':preset==='local'?'http://localhost:8080':'';
        $('cvat-token').value='';$('job-id').value='';$('project-id').value='';$('cvat-org').value='';$('cvat-auth-type').value='auto';
        S.cvatAuthRevision++;syncCvatAddress();$('cvat-environment').value=preset;$('cvat-connection').textContent='Đã đổi máy chủ. Nhập token riêng của máy chủ này rồi kiểm tra kết nối.';invalidatePlan();});
    for(const id of ['cvat-url','cvat-token','cvat-auth-type','cvat-org','job-id','task-name','project-id','scope','skip-existing'])$(id).addEventListener('input',()=>{invalidatePlan();
        if(id==='cvat-token'||id==='cvat-auth-type')S.cvatAuthRevision++;
        if(id==='cvat-url'){const value=$('cvat-url').value.trim().replace(/\/+$/,'');if(value!==S.cvatAddress){$('cvat-token').value='';$('job-id').value='';$('project-id').value='';$('cvat-org').value='';S.cvatAuthRevision++;}syncCvatAddress();}
        if(id==='scope'){S.omittedTransfer.clear();renderTransferScope();}
        if(['cvat-url','cvat-token','cvat-auth-type','cvat-org','job-id','project-id'].includes(id))$('cvat-connection').textContent='';});
    window.addEventListener('beforeunload',e=>{
        const restored=workspaceSnapshot();
        if(S.cur?.draft?.dirty&&!rememberReview()&&!restored){e.preventDefault();e.returnValue='';}
    });
    window.addEventListener('pagehide',workspaceSnapshot);
    const controlTips={
        'btn-create-dataset':'Tạo bộ dữ liệu mới từ ảnh, nhãn, thư mục hoặc ZIP.',
        'btn-edit-images':'Mở danh sách ảnh để xem, thêm hoặc xóa ảnh trong bộ.',
        'btn-edit-labels':'Mở phần xem trước nhãn để kiểm tra hoặc thay tệp.',
        'btn-review-dataset':'Mở bộ dữ liệu đã nạp trong bước Đánh giá & duyệt.',
        'profile-btn':'Mở hồ sơ, thông báo, nhiệm vụ và tùy chọn đăng xuất.',
        'btn-screen-tips':'Mở hướng dẫn sử dụng từng bước ngay trên giao diện.',
        'frame-name':'Mở danh sách ảnh để tìm và chuyển đến ảnh khác.',
        'btn-frame-list-toggle':'Mở hoặc đóng danh sách ảnh trong bộ dữ liệu.',
        'frame-position':'Kéo thanh để chuyển nhanh đến vị trí ảnh trong bộ.',
        'frame-play':'Phát lần lượt các ảnh hoặc tạm dừng phát.',
        'nav-admin':'Mở trang quản lý tài khoản, nhật ký và cấu hình hệ thống.',
        'scoring-config-menu':scoringConfigTip,
        'scoring-history':'Xem trạng thái và thời gian các lượt chấm của bộ đang mở.',
        'score-menu':'Chọn chấm ảnh đang mở, ảnh chưa xử lý hoặc chấm lại cả bộ.',
        'suggestions-menu':'Xem trước các box PAL5 đề nghị giữ, sửa, bỏ hoặc thêm.',
        'btn-approve-suggestions':'Áp dụng gợi ý vào các bản nháp đủ điều kiện sau khi bạn xác nhận.',
        'btn-save-draft':'Lưu bản nháp và giữ nguyên ảnh đang mở.',
        'btn-save-next':'Lưu ảnh đang duyệt và chuyển đến ảnh tiếp theo.',
        'save-menu':'Xem các lần thay đổi của từng ảnh hoặc lưu và sang ảnh tiếp theo.',
        'btn-transfer':'Mở bước chọn đích gửi CVAT sau khi toàn bộ ảnh đã được duyệt và lưu.',
        'btn-plan':'Kiểm tra đích và xem trước ảnh, box sẽ gửi sang CVAT.',
        'btn-apply':'Gửi các nhãn đã duyệt tới đích CVAT sau khi xác nhận.',
        'export-menu':'Tải nhãn, điểm hoặc báo cáo của bộ dữ liệu đang mở.',
        'zoom-reset':'Đưa khung xem về toàn ảnh và bỏ vùng đang phóng to.',
        'btn-next-box':'Chuyển đến box còn cảnh báo tiếp theo trong bộ lọc hiện tại.',
        'clear-focus':'Bỏ chọn box để xem lại các box của ảnh.',
    };
    const stepTips={
        datasets:'Xem các bộ demo và bộ dữ liệu đã nạp.',
        import:'Nạp và kiểm tra ảnh cùng các tệp nhãn.',
        review:'Chấm điểm ảnh và duyệt nhãn trước khi gửi.',
        transfer:'Chọn máy chủ, Job hoặc Task để gửi nhãn đã duyệt.',
    };
    const routeTips={
        Full:'Dùng toàn bộ các box đủ điều kiện của ảnh.',
        Hybrid:'Chọn box cần giữ và chỉnh sửa từng box.',
        Manual:'Duyệt theo tuyến vẽ lại nhãn thủ công trên CVAT.',
    };
    const reviewSectionTips={
        draft:'Chọn tuyến, kiểm tra và sửa các box trong bản nháp của ảnh.',
        missing:'Xem các vùng model nghi thiếu và chọn vùng cần bổ sung.',
        original:'Đối chiếu các box nhãn gốc trên ảnh.',
    };
    const tooltip=document.createElement('div');
    tooltip.id='studio-control-tooltip';
    tooltip.className='studio-control-tooltip';
    tooltip.setAttribute('role','tooltip');
    tooltip.hidden=true;
    let tipTarget,tipTimer,tipDescription;
    const tipControl=target=>target.closest?.('button, summary, a[href], input[type="range"], select, [data-tip]');
    function hideControlTip(){
        clearTimeout(tipTimer);
        tooltip.hidden=true;
        if(tipTarget){
            if(tipDescription)tipTarget.setAttribute('aria-describedby',tipDescription);
            else tipTarget.removeAttribute('aria-describedby');
        }
        tipTarget=null;
    }
    function queueControlTip(control){
        if(!control||control===tipTarget||window.acvScreenTips?.isTourActive())return;
        hideControlTip();
        const owner=control.matches('summary')?control.parentElement:control;
        const help=controlTips[control.id]||controlTips[owner.id];
        const description=control.dataset.tip||(typeof help==='function'?help():help)||
            stepTips[control.dataset.step]||routeTips[control.dataset.route]||
            reviewSectionTips[control.dataset.reviewSection]||control.getAttribute('aria-label')||
            control.title||control.textContent.trim().replace(/\s+/g,' ');
        if(!description)return;
        tipTarget=control;
        tipDescription=control.getAttribute('aria-describedby');
        tipTimer=setTimeout(()=>{
            if(!control.isConnected||!control.getClientRects().length||window.acvScreenTips?.isTourActive())return;
            const dialog=control.closest('dialog[open]');
            (dialog||document.body).append(tooltip);
            tooltip.textContent=control.dataset.tip||description;
            tooltip.hidden=false;
            const rect=control.getBoundingClientRect(),tip=tooltip.getBoundingClientRect();
            tooltip.style.left=Math.max(8,Math.min(innerWidth-tip.width-8,rect.left+(rect.width-tip.width)/2))+'px';
            tooltip.style.top=(rect.bottom+tip.height+16<innerHeight?rect.bottom+8:Math.max(8,rect.top-tip.height-8))+'px';
            control.setAttribute('aria-describedby',[tipDescription,tooltip.id].filter(Boolean).join(' '));
        },360);
    }
    document.addEventListener('pointerover',event=>{if(event.pointerType==='mouse')queueControlTip(tipControl(event.target));});
    document.addEventListener('pointerout',event=>{
        if(tipTarget?.contains(event.target)&&!tipTarget.contains(event.relatedTarget))hideControlTip();
    });
    document.addEventListener('focusin',event=>queueControlTip(tipControl(event.target)));
    document.addEventListener('focusout',hideControlTip);
    document.addEventListener('click',hideControlTip,true);
    document.addEventListener('keydown',event=>{if(event.key==='Escape')hideControlTip();});
    window.addEventListener('scroll',()=>{
        const control=tipTarget;
        if(!control)return;
        hideControlTip();
        const rect=control.getBoundingClientRect();
        if(rect.bottom>0&&rect.top<innerHeight&&control.matches(':hover, :focus-visible'))queueControlTip(control);
    },true);
    window.addEventListener('resize',hideControlTip);
    const initialStudio = boot().then(()=>{document.body.dataset.aceReady='true';}).catch(error=>{document.body.dataset.aceReady='error';report(error);return false;});
    window.acvStudioGuide=async step=>{
        await initialStudio;
        if(S.busy||frameLoading)return 'Studio đang xử lý. Hãy thử lại khi hoàn tất.';
        if(step===S.step)return;
        if(step==='transfer'&&(S.step!=='review'||$('btn-transfer').hidden||$('btn-transfer').disabled)){
            return 'Hãy duyệt và lưu đủ ảnh trước. Khi đủ điều kiện, nút Gửi CVAT sẽ xuất hiện cạnh Lưu bản nháp.';
        }
        if(S.step==='import'&&(pendingIntakeId||chosenFiles.length||editSource||intakeStage==='check')){
            return 'Bạn đang nhập hoặc chỉnh dữ liệu. Hãy xác nhận hoặc hoàn tất bộ đang mở trước khi chuyển bước.';
        }
        if(step==='import'&&S.step==='transfer')return 'Quay về bước 2 trước để giữ đúng tiến trình đang làm.';
        let reason;
        await run(async()=>{
            if(S.step==='datasets'&&['import','review'].includes(step)){
                const demo=libraryRows.find(row=>row.dataset_id==='demo_b')||libraryRows.find(row=>row.scope==='demo');
                if(!demo){reason='Chưa tải được bộ dữ liệu demo.';return;}
                await chooseLibraryDataset(demo,{guided:true});
                if(step==='review')await advanceIntake();
            }else if(step==='import'&&S.step==='review'&&S.dsId){
                if(savedIntake?.dataset_id!==S.dsId)
                    setSavedIntake(await api(DS_API+'/'+encodeURIComponent(S.dsId)+'/inputs'));
                goStep('import');
            }else if(step==='review'&&S.step==='import'){
                if(!await advanceIntake())reason='Hãy nạp dữ liệu trước khi sang bước 2.';
            }else if(!await navigateStudio(step))reason='Studio đang giữ nguyên tiến trình hiện tại.';
        },'Mở bộ dữ liệu hướng dẫn');
        return reason;
    };
    window.acvPageLoad?.track(initialStudio);
})(typeof window!=='undefined'?window:globalThis);
