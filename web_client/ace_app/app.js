/* AutoCVAT standalone review app: upload -> validate -> preview -> score/route -> draft -> confirm -> CVAT.
   Pure logic (aceAppLogic) is separated from the DOM so it can be tested in Node. Requires ace-status.js. */
(function (global) {
    'use strict';

    // ------------------------------------------------------------------ pure logic
    const logic = {
        effort(row) {
            const metric = row?.before_tool?.metrics?.total_edit_units;
            return metric?.status === 'available' && Number.isFinite(metric.value) && metric.value >= 0 ? metric.value : null;
        },
        ordered(items, src, order='total_effort_desc') {
            const metric = i => order === 'quality_asc' ?
                (i.sources[src]?.scored ? i.sources[src]?.before_tool?.quality_score ?? null : null) : logic.effort(i.sources[src]);
            return [...items].sort((a,b) => {
                const name=()=>a.file_name.localeCompare(b.file_name, 'vi') || a.image_id.localeCompare(b.image_id);
                if(order==='name')return name();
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
            const ids = logic.pendingRepairs(result,draft);
            if (ids.length) return {kind:'repairs',ids,message:ids.length+' box đang giữ còn gợi ý sửa chưa duyệt. Dùng gợi ý sửa hoặc xác nhận giữ nhãn gốc trước khi lưu.'};
            if ((logic.needsReason(result.decision,draft) || draft.reviewedOriginal.size) && !draft.reason.trim())
                return {kind:'reason',message:'Bạn đã thay đổi gợi ý hoặc giữ box bị cảnh báo. Ghi chú quyết định ngay bên dưới rồi bấm lưu lại.'};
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
        boxLine(dec, b) {
            const scoreBased = ['high_p_tp', 'mid_p_tp', 'low_p_tp', 'high_reference_score', 'mid_reference_score', 'low_reference_score', 'no_score'];
            const codes = dec.auto_blocked || aceBoxScore(b) == null ? (b.reason_codes || []).filter(c => !scoreBased.includes(c)) : b.reason_codes;
            const verdict = aceVerdict(b, dec.auto_blocked), why = aceReasonPlain(codes);
            return `${b.class_name} · ${aceBoxScoreText(b)}${verdict && verdict !== 'Chưa có điểm' ? ' · ' + verdict : ''}${why ? ' (' + why + ')' : ''}`;
        },
        overlayItems(item, source, mode, result, draft) {
            const out = [];
            if (mode === 'original') {
                if (source === 'annotation') {
                    const assessed = new Map((result?.decision?.boxes || []).map(b => [b.box_id, b]));
                    for (const b of item.annotation_original?.boxes || []) {
                        const bad = (b.issues || []).length > 0;
                        if (!Array.isArray(b.xyxy)) continue;
                        const judged = assessed.get(b.box_id), score = aceScore100(aceBoxScore(judged));
                        out.push({box_id: b.box_id, xyxy: b.xyxy, kind: bad ? 'bad' : 'raw',
                            tag: (bad ? 'LỖI: ' + b.issues.join(', ') : 'GỐC') + ` · ${b.label_raw}` + (score == null ? '' : ` · ${judged?.score_kind === 'reference_agreement' ? 'khớp ' : ''}${score}/100`),
                            title: judged ? logic.boxLine(result.decision, judged) : `${b.label_raw} · chưa có điểm`});
                    }
                } else {
                    for (const b of result?.prediction || []) out.push({box_id: b.box_id, xyxy: b.xyxy, kind: 'raw', tag: 'GỐC',
                        title: result.scoring_method === 'annotation' ? `${b.class_name} · nhãn gốc` :
                            `${b.class_name} · confidence detector ${Number(b.conf).toFixed(2)}`});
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
                const m = logic.mark(dec, draft, b);
                const s100 = aceScore100(aceBoxScore(b));
                out.push({box_id: b.box_id, xyxy, kind: m.kind,
                    tag: `${m.tag}${sent.has(b.box_id) && e ? ' (đã sửa)' : ''} · ${e?.class_name || b.class_name} · ${s100 == null ? 'chưa có điểm' : s100 + '/100'}`,
                    title: logic.boxLine(dec, b) + (sent.has(b.box_id) && e ? ' · điểm là điểm trước sửa, không còn hợp lệ' : '')});
            }
            return out;
        },
        draftBody(result, draft, source) {
            const sent = logic.sentIds(result.decision, draft);
            const edits = {};
            for (const [id, e] of Object.entries(draft.edits)) if (sent.has(id)) edits[id] = e;
            return {source, result_id: result.result_id, route: draft.route,
                selected_box_ids: draft.route === 'Hybrid' ? [...sent] : null,
                override_reason: draft.reason || null, edits,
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
    const S={profile:null,dsId:null,summary:null,order:[],cur:null,stop:false,busy:false,step:'import',files:{image:[],annotation:[]},
        plan:null,planReady:false,planKey:null,transfer:null,classes:[],pageEpoch:0,preflight:null,
        suggestionPlan:null,suggestionContext:null,omittedTransfer:new Set(),journal:null,cvatAuthRevision:0,cvatAddress:null};
    const METHODS={annotation:'PAL5',clc:'CLC theo kế hoạch',reference:'YOLOv8m · đối chiếu'};
    const ACTIONS={keep:'Có đối chứng cùng lớp và vị trí',relabel:'Có thể giữ tọa độ, cần xem lại lớp',
        resize:'Cần xem lại vị trí',relabel_resize:'Cần xem lại cả lớp và vị trí',
        review_duplicate:'Nghi trùng box',review_delete:'Model chưa tìm thấy đối chứng',
        unknown:'Chưa đủ bằng chứng',unsupported:'Lớp hoặc hình học chưa hỗ trợ'};
    const value=v=>v==null?'—':Number(v).toLocaleString('vi-VN',{maximumFractionDigits:1});
    const source=()=>$('source').value;
    const pipeline=()=>$('prelabel-pipeline').value;
    const selectedMethod=()=>$('scoring-method').value;
    const contextKey=()=>JSON.stringify([S.dsId,source(),selectedMethod(),source()==='detector'?pipeline():null]);
    const summaryQuery=()=>new URLSearchParams({scoring_method:selectedMethod(),prelabel_pipeline:pipeline()});
    const processBody=()=>({source:source(),scoring_method:selectedMethod(),...(source()==='detector'?{prelabel_pipeline:pipeline()}:{})});
    function message(text,error=false){const n=$('global-status');n.hidden=!text;n.textContent=text;n.classList.toggle('error',error);}
    function feedbackContext(extra = {}) {
        return {tab: S.step, dataset_id: S.dsId || '', image_id: S.step === 'review' ? S.cur?.image_id || '' : '', ...extra};
    }
    window.acvStudioContext = feedbackContext;
    function report(error, feature = ''){message(error.message,true);
        if(S.step==='transfer'){$('transfer-error').hidden=false;$('transfer-error').textContent=error.message;}
        if(error.code?.startsWith('CVAT_'))invalidatePlan();
        if($('suggestions-dialog').open){$('suggestions-note').textContent=error.message;$('suggestions-note').classList.add('err');
            if(['SUGGESTIONS_STALE','SUGGESTIONS_ALREADY_APPROVED'].includes(error.code))S.suggestionPlan=null;}
        if (feature && (error.status || error.code) && !error.reported) window.acvStudioFeedback?.detected(feedbackContext({
            feature, detail: error.message, error_code: error.code || 'HTTP_' + error.status, stage: 'request',
        }));
        console.error(error);}
    const ok=(id,text)=>{$(id).textContent=text;$(id).classList.remove('err');};
    async function api(path,options={}){let response;try{response=await fetch(path,options);}catch{throw Object.assign(Error('Không kết nối được máy chủ Studio.'),{code:'NETWORK_ERROR'});}
        let data;try{data=await response.json();}catch{throw Object.assign(Error('Máy chủ trả về dữ liệu không hợp lệ.'),{status:response.status,code:'INVALID_RESPONSE'});}
        if(!response.ok){const detail=data?.detail;const error=Error(detail?.message || (typeof detail==='string'?detail:response.statusText));
            error.status=response.status;error.code=detail?.error_code;throw error;}return data;}
    const json=(method,body,headers={})=>({method,headers:{'Content-Type':'application/json',...headers},body:JSON.stringify(body)});
    function invalidatePlan(){S.planReady=false;S.planKey=null;$('confirm-transfer').checked=false;
        $('plan').dataset.stale=String(!!S.plan);refreshApplyButton();}
    function touch(){if(S.busy)return;S.cur.draft.dirty=true;S.cur.draft.saved=false;S.cur.saveIssue=null;invalidatePlan();renderImage();}
    async function run(fn, feature){if(S.busy)return;S.busy=true;document.body.setAttribute('aria-busy','true');message('');
        if(S.step==='transfer')$('transfer-error').hidden=true;
        const controls=[...document.querySelectorAll('[data-action],#profile,#source,#scoring-method,#prelabel-pipeline,#image-files,#annotation-files,#ds-list,#route,#cvat-environment,#cvat-url,#cvat-token,#cvat-auth-type,#cvat-org,#job-id,#task-name,#project-id,input[name=target]')];
        const previous=controls.map(n=>[n,n.disabled]);for(const n of controls)n.disabled=true;
        try{await fn();}catch(error){report(error,feature);}finally{S.busy=false;document.body.removeAttribute('aria-busy');
            for(const [n,d] of previous)if(n.isConnected)n.disabled=d;refreshApplyButton();
            if(S.cur)renderImage();syncPipeline();
            $('btn-approve-suggestions').disabled=!S.suggestionPlan?.ready_images;
            renderTransferScope();refreshJournalButtons();}}
    function guard(id,fn){$(id).addEventListener('click',event=>run(fn,event.currentTarget.textContent.trim()));}
    function goStep(step){
        S.step=step;for(const k of ['import','review','transfer'])$('page-'+k).hidden=k!==step;
        for(const b of document.querySelectorAll('[data-step]'))b.classList.toggle('active',b.dataset.step===step);
        $('review-empty').hidden=$('transfer-empty').hidden=Boolean(S.summary);
        $('page-title').textContent={import:'Nhập dữ liệu',review:'Đánh giá & duyệt',transfer:'Gửi sang CVAT'}[step];
        if(step==='transfer'){renderApproval();if(!$('task-name').value)$('task-name').value=S.summary?.dataset?.name || '';}
        window.scrollTo({top:0,behavior:'instant'});}
    async function dirtyAllowed(){return !S.cur?.draft?.dirty || await window.acvConfirm('Bản nháp ảnh hiện tại chưa lưu. Bỏ thay đổi?', { title: 'Chưa lưu bản nháp', okText: 'Bỏ thay đổi', danger: true });}
    async function boot(){
        const [h,profiles]=await Promise.all([api('/health'),api('/m31/ace/profiles')]);
        $('server').textContent='● Localhost · '+(h.device_name || h.device || 'CPU');
        const select=$('profile');select.replaceChildren();
        for(const p of profiles.profiles || [])select.appendChild(el('option',p.label?.split('· checkpoint')[0] || p.name,{value:p.name}));
        if(!select.options.length)throw Error('Chưa có bộ cấu hình ACE. Kiểm tra configs/ace_profiles.json.');
        S.profile=select.value;$('cvat-url').value=localStorage.getItem('ace_app_cvat_url') || 'http://localhost:8080';syncCvatAddress();
        await Promise.all([preflight(),refreshDatasetList()]);
        const last=localStorage.getItem('ace_app_last_ds');
        if(last){try{await openDataset(last);}catch(error){localStorage.removeItem('ace_app_last_ds');message('Không mở lại được phiên cũ: '+error.message,true);}}
    }
    async function preflight(){const p=await api('/m31/ace/preflight?profile='+encodeURIComponent(S.profile));S.preflight=p;
        $('preflight').replaceChildren(...acePreflightLines(p).map(line=>el('div',line)));
        const roles=p.prelabel_roles,host=$('model-roles');host.replaceChildren();
        if(roles)for(const [label,k] of [['Tạo nhãn','generator'],['Đánh giá','evaluator']]){
            const r=roles[k];host.appendChild(el('div',label+': '+(r?.name || 'Chưa cấu hình')+' · '+(r?.status==='ok'?'Sẵn sàng':r?.message || 'Chưa sẵn sàng')));}
        syncPipeline();
    }
    function syncPipeline(){const generate=source()==='detector';$('generator-controls').hidden=!generate;
        if(generate)$('scoring-method').value=pipeline()==='pal5_clc'?'clc':'annotation';
        $('scoring-method').disabled=S.busy||generate;
        if(!S.preflight)return;
        const host=$('generator-ready');host.replaceChildren();
        if(pipeline()==='yolo11s_pal5'){
            for(const [label,k] of [['Model tạo nhãn','generator'],['Model đánh giá','evaluator']]){
                const r=S.preflight.prelabel_roles?.[k];host.appendChild(el('div',label+': '+(r?.name || 'Chưa cấu hình')+' — '+(r?.status==='ok'?'Sẵn sàng':r?.message || 'Chưa sẵn sàng')));}
        }else if(pipeline()==='pal5_prelabel'){
            const p=S.preflight.prelabel_roles?.evaluator;
            host.appendChild(el('div','Model tạo nhãn: PAL5 — '+(p?.status==='ok'?'Sẵn sàng':p?.message || 'Chưa sẵn sàng')));
            host.appendChild(el('div','Chỉ tạo pre-label; chưa có điểm chất lượng/công sửa. Kiểm tra box trước khi xác nhận gửi CVAT.'));
        }else{
            const c=S.preflight.components || {};
            host.appendChild(el('div','Model tạo nhãn: PAL vòng 5 — '+(c.detector?.status==='ok'?'Sẵn sàng':'Chưa sẵn sàng')));
            host.appendChild(el('div','Bộ chấm CLC & công sửa — '+(['extractor','scorer','correction','ops_policy'].every(k=>c[k]?.status==='ok')?'Sẵn sàng':'Cần kiểm tra cấu hình model ở bước Nhập dữ liệu')));
        }
    }
    async function importCvat(){if(!(await dirtyAllowed()))return;const token=$('import-cvat-token').value.trim();if(!token)throw Error('Nhập token CVAT để đọc Job.');
        const file=$('import-xml').files[0];if(file&&file.size>20*1024*1024)throw Error('XML tối đa 20 MB.');
        $('import-cvat-status').textContent='Đang đọc ảnh gốc và annotation từ CVAT…';
        const body={profile:S.profile,name:$('ds-name').value.trim(),cvat_url:$('import-cvat-url').value.trim(),organization:$('import-cvat-org').value.trim() || null,job_id:Number($('import-job-id').value),xml_text:file?await file.text():null};
        const created=await api('/m31/ace/ds/from-cvat',json('POST',body,{'X-CVAT-Token':token,'X-CVAT-Auth-Type':$('import-cvat-auth-type').value}));
        $('cvat-url').value=body.cvat_url;$('job-id').value=body.job_id;
        $('cvat-token').value=token;$('cvat-auth-type').value=$('import-cvat-auth-type').value;$('cvat-org').value=body.organization || '';syncCvatAddress();
        await refreshDatasetList();await openDataset(created.dataset.dataset_id);
        message('Đã đọc snapshot từ CVAT. Chấm và duyệt trên web; annotation trên Job chưa bị thay đổi.');
        $('import-cvat-status').textContent='Đã tải xong. Chưa thay đổi CVAT.';
    }
    async function refreshDatasetList(){const list=await api('/m31/ace/ds');$('ds-list').replaceChildren();
        for(const ds of list.datasets || [])$('ds-list').appendChild(el('option',ds.name+' · '+(ds.n_images ?? '?')+' ảnh',{value:ds.dataset_id}));}
    function renderFiles(kind){const files=S.files[kind],host=$('selected-'+kind+'-files');host.replaceChildren();
        $(kind+'-files-status').textContent=files.length?files.length+' tệp đã chọn':kind==='image'?'Chưa chọn ảnh':'Chưa chọn nhãn · có thể tạo pre-label ở bước sau';
        for(const [index,f] of files.entries()){
            const chip=el('span',null,{class:'file-chip'});chip.appendChild(el('span',f.name+' · '+(f.size/1024).toFixed(0)+' KB'));
            chip.appendChild(el('button','×',{type:'button','data-action':'','aria-label':'Bỏ tệp '+f.name,onclick:()=>{if(S.busy)return;S.files[kind].splice(index,1);renderFiles(kind);}}));host.appendChild(chip);
        }
    }
    function addFiles(kind,chosen){if(S.busy)return;
        const files=[...chosen],allowed=kind==='image'?/\.(jpe?g|png|bmp|webp|zip)$/i:/\.(xml|json|txt|jsonl|names|zip)$/i;
        const invalid=files.filter(f=>!allowed.test(f.name));
        if(invalid.length){message('Sai loại tệp: '+invalid.map(f=>f.name).join(', ')+'. Hãy chọn vào ô '+(kind==='image'?'Annotation.':'Image.'),true);return;}
        const existing=new Map(S.files[kind].map(f=>[f.name,f]));
        for(const f of files)existing.set(f.name,f);
        S.files[kind]=[...existing.values()];renderFiles(kind);message('');
    }
    async function upload(){if(!S.files.image.length)throw Error('Chọn ảnh hoặc ZIP ảnh ở mục 1. Image trước.');
        const form=new FormData();form.append('profile',S.profile);form.append('name',$('ds-name').value.trim());
        for(const f of [...S.files.image,...S.files.annotation])form.append('files',f,f.name);
        ok('upload-status','Đang tải lên và kiểm tra tên ảnh, lớp, tọa độ…');
        const created=await api('/m31/ace/ds',{method:'POST',body:form});
        await refreshDatasetList();await openDataset(created.dataset.dataset_id);
        message('Đã nhận ảnh và annotation. Chọn chấm một ảnh hoặc toàn bộ để bắt đầu.');
    }
    async function openDataset(id){if(!id)throw Error('Chưa chọn bộ dữ liệu.');if(!(await dirtyAllowed()))return;
        S.cur?.viewport?.destroy();S.cur=null;S.dsId=id;S.pageEpoch++;S.plan=null;S.transfer=null;S.journal=null;
        S.omittedTransfer.clear();S.suggestionPlan=null;invalidatePlan();
        S.summary=await api('/m31/ace/ds/'+id+'?'+summaryQuery());
        S.classes=S.summary.dataset.validation.model_classes || [];
        S.profile=S.summary.dataset.profile;$('profile').value=S.profile;
        $('ds-list').value=id;localStorage.setItem('ace_app_last_ds',id);
        $('ds-title').textContent=S.summary.dataset.name;
        $('sec-dataset').hidden=false;$('sec-cvat').hidden=false;$('sec-image').hidden=true;
        $('source').value=S.summary.dataset.annotation?'annotation':'detector';
        if(!S.summary.dataset.validation.n_annotated)$('source').value='detector';
        syncPipeline();await preflight();
        S.summary=await api('/m31/ace/ds/'+id+'?'+summaryQuery());
        previousChoice=[source(),selectedMethod(),pipeline()];
        renderValidation();renderDataset();goStep('review');
        const stored=localStorage.getItem('ace_web_transfer_'+id);
        if(stored){try{S.transfer=JSON.parse(stored);
            $('cvat-token').value='';$('cvat-url').value=S.transfer.cvat_url;$('cvat-org').value=S.transfer.organization || '';
            $('cvat-auth-type').value='auto';S.cvatAuthRevision++;syncCvatAddress();
            const j=await api('/m31/ace/ds/'+id+'/cvat/journal/'+S.transfer.plan_id);showJournal(j);
            if(!['verified','undone','failed'].includes(j.phase))message('Lần gửi trước cần đối soát. Mở bước Gửi sang CVAT và nhập lại token để kiểm tra.',true);}
            catch(error){message('Có thông tin lần gửi trước; hãy đối soát trước khi gửi tiếp.',true);}}
        if(S.order.length)await openImage(S.order[0],true);
    }
    function renderValidation(){const v=S.summary.dataset.validation,host=$('validation');host.replaceChildren();
        for(const text of [v.n_images+' ảnh · '+v.n_annotated+' ảnh có annotation · '+v.n_boxes+' box',
            'Định dạng: '+(v.format || 'không có annotation')])host.appendChild(el('div',text));
        for(const [key,label] of [['unknown_labels','Lớp chưa hỗ trợ'],['unmatched_annotation_entries','Annotation chưa khớp ảnh'],['images_without_annotation','Ảnh chưa có annotation']])
            if(v[key]?.length)host.appendChild(el('div',label+': '+v[key].join(', '),{class:'err'}));
        for(const im of v.bad_images || [])host.appendChild(el('div',im.file+': '+im.error,{class:'err'}));}
    async function reloadSummary(){const key=contextKey();const r=await api('/m31/ace/ds/'+S.dsId+'?'+summaryQuery());
        if(contextKey()!==key)return;S.summary=r;renderDataset();}
    function renderDataset(){if(!S.summary)return;const src=source(),c=S.summary.counts[src],n=S.summary.n_images;
        const approved=S.summary.items.filter(i=>i.sources[src]?.draft_saved).length;
        $('counts').textContent='Đã chấm '+c.scored+'/'+n+' ảnh · đã duyệt '+approved+' · chưa chấm được '+c.unscored+'.';
        const stats=$('dataset-stats');stats.replaceChildren();
        for(const [number,label] of [[n,'Tổng số ảnh'],[c.scored,'Ảnh có điểm'],[approved,'Đã duyệt'],[c.Full,'Gợi ý Full'],[c.Hybrid,'Gợi ý Hybrid'],[c.Manual,'Gợi ý Manual']]){
            const card=el('div',null,{class:'dataset-stat'});card.append(el('strong',number),el('span',label));stats.appendChild(card);}
        const baseline=src==='annotation'?S.summary.before_tool:S.summary.prelabel_before_tool;
        const effort=$('dataset-effort');effort.replaceChildren();
        effort.appendChild(el('strong','Công sửa trên nhãn gốc · trước khi lọc'));
        const total=baseline?.metrics?.total_edit_units;
        effort.appendChild(el('p',total?.value==null?'Chưa đủ dữ liệu để tổng hợp công sửa.':
            '≈ '+value(total.value)+' thao tác gợi ý · '+total.measured_images+'/'+n+' ảnh có ước lượng'+(total.status==='partial'?' · tổng một phần, chưa phải toàn dataset.':'.')));
        effort.appendChild(el('small','Không phải số phút. Chưa chấm không được tính là 0; không suy ra công tiết kiệm sau khi loại box.'));
        const classSelect=$('class-filter'),chosenClass=classSelect.value;
        classSelect.replaceChildren(el('option','Tất cả lớp',{value:''}),...S.classes.map(c=>el('option',c,{value:c})));
        classSelect.value=chosenClass;
        const filter=$('filter').value,cl=classSelect.value,hint=$('hint-filter').value,search=$('image-search').value.trim().toLowerCase();
        const items=logic.ordered(S.summary.items.filter(i=>{const r=i.sources[src];
            if(search&&!i.file_name.toLowerCase().includes(search))return false;
            if(cl&&!r?.classes?.includes(cl))return false;
            if(hint==='__missing'&&!(r?.before_tool?.metrics?.add_boxes?.value>0))return false;
            if(hint&&hint!=='__missing'&&!r?.hints?.includes(hint))return false;
            if(filter==='__none')return !r;if(filter==='__reviewed')return !!r?.draft_saved;
            if(filter==='__pending')return !r?.draft_saved;if(filter==='none')return !!r&&!r.suggested_route;return !filter||r?.suggested_route===filter;
        }),src,$('image-sort').value);
        S.order=items.map(i=>i.image_id);const host=$('image-list');host.replaceChildren();
        for(const it of items){const r=it.sources[src],b=el('button',null,{type:'button',class:'image-tile','data-active':String(S.cur?.image_id===it.image_id)});
            const img=el('img',null,{src:'/m31/ace/ds/'+S.dsId+'/image/'+encodeURIComponent(it.image_id),alt:'',loading:'lazy'});
            const text=el('div');text.append(el('strong',it.file_name,{title:it.file_name}),el('small',r?(r.draft_saved?'✓ Đã duyệt · ':'')+(r.suggested_route || 'Chưa có tuyến'):'Chưa chấm'));
            if(r){const e=logic.effort(r);text.appendChild(el('small','Công sửa '+(e==null?'chưa có':'≈ '+value(e))+' · '+
                (ACE_EFFORT_LEVEL_VI[r.effort_label?.level] || 'Chưa xếp mức')));}
            b.append(img,text);b.addEventListener('click',()=>{if(!S.busy)openImage(it.image_id).catch(report);});host.appendChild(b);}
        if(!items.length)host.appendChild(el('p','Không có ảnh trong bộ lọc này.',{class:'empty-state'}));
        global.AutoCVATClassReport.render($('class-report'),src==='annotation'?S.summary.class_report:S.summary.prelabel_class_report,
            {onExample:async ex=>{if(S.busy)return;const opened=await openImage(ex.image_id);if(opened!==false&&ex.box_id)focusBox(ex.box_id,ex.xyxy);},onError:report});
        renderApproval();}
    async function openImage(id,force=false){if(!force&&!(await dirtyAllowed()))return false;const key=contextKey(),epoch=++S.pageEpoch;
        const item=await api('/m31/ace/ds/'+S.dsId+'/item/'+encodeURIComponent(id));
        if(key!==contextKey()||epoch!==S.pageEpoch)return false;
        S.cur?.viewport?.destroy();const stored=item.results[source()] || null;
        const result=stored&&(stored.scoring_method!==selectedMethod() || source()==='detector'&&stored.prelabel_pipeline!==pipeline())?null:stored;
        S.cur={image_id:id,item,result,draft:result?logic.draftFromServer(result):null,active:null,view:null,viewport:null};
        $('sec-image').hidden=false;$('img-title').textContent=item.image.file_name;
        $('override-reason').value=S.cur.draft?.reason || '';renderImage();renderDataset();return true;}
    function renderCards(r){const host=$('scorecards');host.replaceChildren();if(!r)return;
        const d=r.decision,v=d.estimates.values || {},states=d.estimates.component_status || {},scored=aceIsScored(r)&&!d.auto_blocked;
        const fields=[['Công sửa dự kiến',v.total_edit_units,'thao tác, chưa phải phút','total_edit_units'],
            ['Điểm box trung bình',d.image.quality_score,d.scorer?.score_kind==='reference_agreement'?'mức đồng thuận, không phải accuracy':'ước lượng CLC, chưa phải accuracy','quality'],
            ['Xóa / nghi thừa',v.delete_boxes,'box','delete_boxes'],['Đổi lớp',v.relabel_operations,'lần','relabel_operations'],
            ['Chỉnh vị trí',v.resize_operations,'box','resize_operations'],['Thêm / nghi thiếu',v.add_boxes,'box','add_boxes']];
        for(const [label,val,unit,k] of fields){const available=scored&&val!=null&&!(states[k]==='unavailable');
            const c=el('div',null,{class:'score-card','data-metric':k});c.append(el('span',label),el('strong',available?(k==='quality'?'':'≈ ')+value(val)+(k==='quality'?'/100':''):'—'),el('small',available?unit:'Chưa có ước lượng'));host.appendChild(c);}}
    function renderImage(){const cur=S.cur;if(!cur)return;const r=cur.result;
        setImageCompute(r?.compute ? computeText(r.compute) : '');
        $('image-position').textContent='Ảnh '+(S.order.indexOf(cur.image_id)+1)+' / '+S.order.length+' · '+cur.item.image.width+' × '+cur.item.image.height;
        $('btn-prev').disabled=S.order.indexOf(cur.image_id)<=0;$('btn-next').disabled=S.order.indexOf(cur.image_id)>=S.order.length-1;
        $('outcome').dataset.outcome=r?.outcome || '';$('outcome').textContent=r?
            (METHODS[r.scoring_method] || 'Đánh giá')+' · '+aceOutcomeText(r):'Chưa có điểm. Bấm Chấm ảnh này để đánh giá.';
        $('sec-draft').hidden=!r;$('btn-save-draft').disabled=!r||!cur.draft?.route||S.busy;
        $('btn-save-next').disabled=$('btn-save-draft').disabled;
        $('btn-suggestions').disabled=S.busy||!r||r.scoring_method!=='annotation'||!aceIsScored(r)||r.decision.auto_blocked;
        if(r){const d=r.decision,dr=cur.draft;$('badge').dataset.route=d.route || 'none';$('badge').textContent=aceRouteBadge(d).replace('Đề xuất:','Gợi ý ban đầu:');
            const geometryKeys=new Set(d.boxes.map(b=>JSON.stringify([b.class_name,b.xyxy]))),duplicates=d.boxes.length-geometryKeys.size;
            $('why').textContent=aceRouteWhy(d);$('warning').textContent=(duplicates?
                'Nhãn gốc có '+duplicates+' box trùng lớp và tọa độ, chồng khít nên khó thấy trên ảnh. ':'')+
                'Điểm và công sửa bên dưới thuộc nhãn gốc trước khi sửa/lọc; model có thể sai hoặc bỏ sót.';
            renderCards(r);appendEffortLabel($('scorecards'),{effortLabel:d.effort_label,available:aceIsScored(r)&&!d.auto_blocked,empty:!d.boxes.length});$('metrics').textContent=logic.metricsText(r);
            for(const n of document.querySelectorAll('#route-cards [data-route]')){n.disabled=!d.allowed_routes[n.dataset.route];n.dataset.selected=String(dr.route===n.dataset.route);n.setAttribute('aria-pressed',String(dr.route===n.dataset.route));}
            $('route').value=dr.route || '';$('manual-note').hidden=dr.route!=='Manual';$('btn-show-original').textContent=dr.showOriginal?'Ẩn nhãn gốc':'Xem nhãn gốc';
            const pending=logic.pendingRepairs(r,dr).length;$('draft-counts').textContent=logic.countsText(r,dr);
            $('notice').textContent=pending?pending+' box cần duyệt gợi ý sửa trước khi lưu.':dr.notice || '';
            $('draft-status').textContent=dr.dirty?'Bản nháp có thay đổi, chưa duyệt.':dr.saved?'✓ Đã duyệt và lưu. Chưa gửi CVAT.':'Kiểm tra rồi bấm Đồng ý & lưu bản nháp.';
            renderSaveFeedback();
            $('stages').replaceChildren(...aceStageLines(r.stages).map(l=>el('div',l)));$('policy-label').textContent=d.policy.label;
            $('reasons').replaceChildren(...d.reasons.map(x=>el('li',x.text)));
            const eff=aceEffortLines(d.estimates);$('effort').replaceChildren(...eff.lines.map(l=>el('li',l)));$('tech-effort').textContent=eff.detail;
        }
        renderBoxes();renderMissing();renderOverlay();}
    function renderSaveFeedback(){const cur=S.cur,dr=cur?.draft;if(!dr)return;
        const issue=cur.saveIssue,host=$('draft-save-feedback');host.hidden=!issue;
        $('draft-save-error').textContent=issue?.message || '';
        $('btn-review-pending').hidden=issue?.kind!=='repairs';
        $('override-reason').setAttribute('aria-invalid',String(issue?.kind==='reason'));
        $('draft-reason-field').hidden=!(logic.needsReason(cur.result.decision,dr)||dr.reviewedOriginal.size||dr.reason);
    }
    function viewMode(){return document.querySelector('input[name="view"]:checked').value;}
    function renderOverlay(){const cur=S.cur,host=$('canvas');cur?.viewport?.destroy();host.replaceChildren();if(!cur)return;
        const im=cur.item.image,ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
        const image=document.createElementNS(ns,'image');image.setAttribute('href','/m31/ace/ds/'+S.dsId+'/image/'+encodeURIComponent(cur.image_id));
        image.setAttribute('width',im.width);image.setAttribute('height',im.height);svg.appendChild(image);
        const fallback={route:'Manual',selected:new Set(),edits:{}};
        const items=logic.overlayItems(cur.item,source(),cur.result?viewMode():'original',cur.result,cur.draft || fallback);
        const candidates=cur.result?.missing_candidates || [];
        for(const c of candidates)if(cur.active===c.candidate_id || viewMode()==='draft'&&cur.draft?.addedIds.has(c.candidate_id))
            items.push({box_id:c.candidate_id,xyxy:c.xyxy,kind:'missing',tag:c.class_name+(cur.draft?.addedIds.has(c.candidate_id)?' · Đã chọn thêm':' · nghi thiếu'),title:'Vùng model gợi ý, cần bạn kiểm tra.'});
        const sent=cur.result&&cur.draft?logic.sentIds(cur.result.decision,cur.draft):new Set();
        $('preview-caption').textContent=viewMode()==='original'?'Nhãn gốc · chưa bị thay đổi':
            'Bản nháp · '+(sent.size+(cur.result?logic.candidateIds(cur.result,cur.draft).length:0))+' box sẽ gửi'+(cur.draft?.dirty?' · chưa lưu':'');
        const colors={send:'#4fc28f',review:'#ffc358',exclude:'#f1827b',raw:'#76b3f6',bad:'#c094ff',missing:'#c5a3ff'};
        for(const item of items){if(!previewRegionValid(item.xyxy,im.width,im.height))continue;
            if(viewMode()==='draft'&&!$('show-excluded').checked&&cur.active!==item.box_id&&
                !sent.has(item.box_id)&&!cur.draft?.addedIds.has(item.box_id)&&!cur.draft?.showOriginal)continue;
            if($('focus-only').checked&&cur.active&&cur.active!==item.box_id)continue;
            const [x,y,x2,y2]=item.xyxy,rect=document.createElementNS(ns,'rect');
            for(const [k,v] of Object.entries({x,y,width:x2-x,height:y2-y,fill:'transparent',stroke:colors[item.kind] || colors.raw,
                'stroke-width':cur.active===item.box_id?3:1.8,'data-box-id':item.box_id,'stroke-dasharray':['review','missing'].includes(item.kind)?'5 3':'none'}))rect.setAttribute(k,v);
            const title=document.createElementNS(ns,'title');title.textContent=item.title;rect.appendChild(title);
            rect.addEventListener('click',()=>{if(!cur.viewport?.clickAllowed())return;focusBox(item.box_id,item.xyxy);});svg.appendChild(rect);
            if($('show-labels').checked || cur.active===item.box_id){const text=document.createElementNS(ns,'text');text.textContent=item.tag;
                text.setAttribute('class','preview-caption');text.setAttribute('data-preview-label','true');text.setAttribute('data-preview-x',x);text.setAttribute('data-preview-y',y);svg.appendChild(text);}
        }
        host.appendChild(svg);cur.viewport=previewViewport(svg,{width:im.width,height:im.height,initial:cur.view,
            onChange:(v,percent)=>{cur.view=v;$('zoom-label').textContent=percent+'%';}});}
    function focusBox(id,xyxy){const cur=S.cur;if(!cur)return;cur.active=id;
        const b=cur.result?.decision.boxes.find(b=>b.box_id===id) || cur.item.annotation_original?.boxes.find(b=>b.box_id===id);
        const region=xyxy || b?.xyxy;if(previewRegionValid(region,cur.item.image.width,cur.item.image.height))
            cur.view=previewBoxView(region,cur.item.image.width,cur.item.image.height);
        renderOverlay();for(const n of document.querySelectorAll('.brow'))n.dataset.active=String(n.dataset.boxId===id);}
    function selectBox(b,keep){if(S.busy)return;const {decision:d}=S.cur.result,dr=S.cur.draft;
        if(!d.allowed_routes.Hybrid)return;if(dr.route==='Full'&&!keep){dr.route='Hybrid';dr.selected=new Set(d.draft.Full);}
        else if(dr.route!=='Full'&&dr.route!=='Hybrid'){dr.route='Hybrid';dr.selected=new Set();}
        if(dr.route==='Hybrid'){if(keep)dr.selected.add(b.box_id);else{dr.selected.delete(b.box_id);delete dr.edits[b.box_id];dr.reviewedOriginal.delete(b.box_id);}}touch();}
    function applySuggestion(b){if(S.busy||!b.suggested_edit)return;selectBox(b,true);
        S.cur.draft.edits[b.box_id]=structuredClone(b.suggested_edit);S.cur.draft.reviewedOriginal.delete(b.box_id);touch();}
    function keepOriginal(b){if(S.busy)return;selectBox(b,true);delete S.cur.draft.edits[b.box_id];S.cur.draft.reviewedOriginal.add(b.box_id);
        if(!$('override-reason').value.trim())$('override-reason').value='Đã kiểm tra và chọn giữ nguyên box đang bị cảnh báo.';
        S.cur.draft.reason=$('override-reason').value;touch();}
    function renderBoxes(){const host=$('boxes');host.replaceChildren();const cur=S.cur;if(!cur?.result)return;const d=cur.result.decision,dr=cur.draft;
        if(dr.route==='Manual'&&!dr.showOriginal)return;const sent=logic.sentIds(d,dr);
        for(const [index,b] of d.boxes.entries()){
            const filter=$('box-filter').value;
            if(filter==='__kept'&&!sent.has(b.box_id)||filter==='__excluded'&&sent.has(b.box_id)||
                filter==='__flagged'&&b.decision==='keep'&&!b.requires_edit_review)continue;
            const row=el('article',null,{class:'brow','data-box-id':b.box_id,'data-active':String(cur.active===b.box_id)});
            const head=el('div',null,{class:'box-card-head'});head.append(el('strong','#'+(index+1)+' · '+(dr.edits[b.box_id]?.class_name || b.class_name)),
                el('span',dr.edits[b.box_id]?'Đã sửa · chưa chấm lại':aceBoxScore(b)==null?'Chưa có điểm':value(100*aceBoxScore(b))+'/100',{class:'box-score'}));row.appendChild(head);
            row.appendChild(el('p',dr.edits[b.box_id]?'Đã sửa trong bản nháp · điểm hiển thị là trước sửa':ACTIONS[b.suggested_action] || aceReasonPlain(b.reason_codes),{class:'box-reason'}));
            const tools=el('div',null,{class:'box-tools'});tools.appendChild(el('button','Xem box',{type:'button',onclick:()=>focusBox(b.box_id,dr.edits[b.box_id]?.xyxy || b.xyxy)}));row.appendChild(tools);
            if(['Full','Hybrid'].includes(dr.route)&&d.allowed_routes[dr.route]&&d.draft.Full.includes(b.box_id)){
                row.appendChild(boxChoiceControl({boxId:b.box_id,value:sent.has(b.box_id)?'keep':'remove',disabled:S.busy,
                    onKeep:()=>selectBox(b,true),onRemove:()=>selectBox(b,false)}));}
            if(b.requires_edit_review&&sent.has(b.box_id)&&dr.route!=='Manual'){
                tools.appendChild(el('button','Dùng gợi ý sửa',{type:'button',onclick:()=>applySuggestion(b)}));
                tools.appendChild(el('button',dr.reviewedOriginal.has(b.box_id)?'✓ Đã duyệt giữ nguyên':'Giữ nhãn gốc',{type:'button',onclick:()=>keepOriginal(b)}));}
            if(sent.has(b.box_id)&&dr.route!=='Manual'){
                const details=el('details');details.appendChild(el('summary','Sửa lớp / tọa độ'));
                const edit=el('div',null,{class:'edit'}),select=el('select',null,{'aria-label':'Lớp của box '+(index+1)});
                for(const name of S.classes)select.appendChild(el('option',name,{value:name}));select.value=dr.edits[b.box_id]?.class_name || b.class_name;
                select.addEventListener('change',()=>setEdit(b,{class_name:select.value}));edit.appendChild(select);
                const inputs=(dr.edits[b.box_id]?.xyxy || b.xyxy).map((v,i)=>{const n=el('input',null,{type:'number',step:'.1',value:Math.round(v*10)/10,'aria-label':['x1','y1','x2','y2'][i]});edit.appendChild(n);return n;});
                edit.appendChild(el('button','Lưu tọa độ',{type:'button',onclick:()=>setEdit(b,{xyxy:inputs.map(n=>Number(n.value))})}));details.appendChild(edit);row.appendChild(details);}
            host.appendChild(row);}
        if(!host.childElementCount)host.appendChild(el('p','Không có box trong bộ lọc này.',{class:'helper'}));
    }
    function setEdit(b,patch){if(S.busy)return;const im=S.cur.item.image,e={...(S.cur.draft.edits[b.box_id] || {}),...patch};
        if(e.xyxy&&!previewRegionValid(e.xyxy,im.width,im.height))return report(Error('Tọa độ phải nằm trong ảnh và x1 < x2, y1 < y2.'));
        if(e.class_name===b.class_name)delete e.class_name;if(e.xyxy&&e.xyxy.every((v,i)=>Math.abs(v-b.xyxy[i])<1e-6))delete e.xyxy;
        if(Object.keys(e).length)S.cur.draft.edits[b.box_id]=e;else delete S.cur.draft.edits[b.box_id];touch();}
    function renderMissing(){const host=$('missing-candidates');host.replaceChildren();const cur=S.cur;if(!cur?.result)return;
        const candidates=cur.result.missing_candidates || [];if(!candidates.length)return;
        host.appendChild(el('h3','Vùng nghi thiếu · '+candidates.length));host.appendChild(el('p','Gợi ý từ model, chưa phải nhãn đúng. Xem vùng trước khi thêm.',{class:'helper'}));
        for(const c of candidates){const card=el('div',null,{class:'missing-card','data-candidate-id':c.candidate_id});card.appendChild(el('strong',c.class_name));
            card.appendChild(el('p',cur.draft.addedIds.has(c.candidate_id)?'✓ Đã chọn thêm vào nháp Hybrid':'Chưa thêm vào bản nháp'));
            const tools=el('div',null,{class:'box-tools'});tools.appendChild(el('button','Xem vùng',{type:'button',onclick:()=>focusBox(c.candidate_id,c.xyxy)}));
            const add=el('button',cur.draft.addedIds.has(c.candidate_id)?'Bỏ chọn thêm':'Thêm vào nháp',{type:'button',onclick:()=>{
                if(S.busy)return;logic.toggleCandidate(cur.result,cur.draft,c.candidate_id);touch();}});
            add.disabled=!cur.result.decision.allowed_routes.Hybrid||!previewRegionValid(c.xyxy,cur.item.image.width,cur.item.image.height);tools.appendChild(add);card.appendChild(tools);host.appendChild(card);}
    }
    function processingFailed(result){
        return ['TECHNICAL_ERROR','INPUT_ERROR'].includes(result.outcome)
            || Object.values(result.stages || {}).some(stage=>['failed','error'].includes(stage?.status));
    }
    function computeDevice(device) {
        if (!device) return '';
        if (device === 'cpu') return 'CPU';
        if (/^(cuda|mps|xpu|\d)/i.test(device)) return 'GPU';
        return '';
    }
    function computeText(compute) {
        const hardware = computeDevice(compute.device) || 'Thiết bị chưa ghi nhận';
        const time = Number.isFinite(compute.elapsed_ms) ? ` · ${compute.elapsed_ms.toLocaleString('vi-VN')} ms` : '';
        return (compute.fallback ? 'GPU → CPU' : hardware) + time;
    }
    function setImageCompute(text) {
        const output = $('image-compute');
        output.textContent = text;
        output.hidden = !text;
    }
    async function processImageRequest(dataset, image, body, onProgress) {
        const run = crypto.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
        const started = performance.now();
        let lastProgress = {};
        function progress(event) {
            if (event.detail?.run !== run) return;
            lastProgress = event.detail;
            const {device, fallback} = lastProgress;
            onProgress(device === 'gpu_wait' ? 'Đang chờ GPU' : (fallback ? 'GPU không khả dụng · Đang xử lý bằng CPU' : `Đang xử lý bằng ${computeDevice(device) || 'thiết bị đã chọn'}`));
        }
        window.addEventListener('acv:compute', progress);
        onProgress('Đang chuẩn bị ảnh');
        try {
            const result = await api('/m31/ace/ds/' + dataset + '/item/' + encodeURIComponent(image) + '/process',
                json('POST', {...body, progress_id: run}));
            return result;
        } catch (error) {
            const elapsed = Math.round(performance.now() - started);
            const measured = `${elapsed} ms${computeDevice(lastProgress.device) ? ' · ' + computeText(lastProgress) : ''}`;
            onProgress(`Yêu cầu lỗi · ${measured}`);
            error.message += ` (${measured})`;
            throw error;
        } finally {
            window.removeEventListener('acv:compute', progress);
        }
    }
    function processingMessage(result) {
        const stage = Object.values(result.stages || {}).find(item => ['failed','error'].includes(item?.status));
        return stage?.message || result.stages?.scoring?.message || aceOutcomeText(result);
    }
    function scoringFailure(result) {
        const [stage, failed] = Object.entries(result.stages || {}).find(([, item]) => ['failed','error'].includes(item?.status)) || [];
        return { stage: stage || 'scoring', error_code: failed?.code || result.outcome || 'SCORING_FAILED',
            outcome: result.outcome, detail: processingMessage(result) };
    }
    async function processCurrent() {
        if (!S.cur) throw Error('Chọn ảnh trước.');
        const id = S.cur.image_id, key = contextKey();
        if (!(await dirtyAllowed())) return;
        message('Đang chấm ảnh…');
        const processed = await processImageRequest(S.dsId, id, processBody(), setImageCompute);
        if (contextKey() !== key) return;
        invalidatePlan();
        await openImage(id, true);
        await reloadSummary();
        if (processed.compute) setImageCompute(computeText(processed.compute));
        message(aceIsScored(processed) ? 'Đã xử lý ảnh. Hãy kiểm tra điểm và duyệt bản nháp.' : processingMessage(processed),
            processingFailed(processed));
        if (processingFailed(processed)) window.acvStudioFeedback?.detected(feedbackContext({
            ...scoringFailure(processed), feature: 'Chấm ảnh này', image_id: id,
        }));
    }
    async function processAll() {
        if (!S.summary) throw Error('Mở bộ dữ liệu trước.');
        if (!(await dirtyAllowed())) return;
        S.stop = false;
        const items = S.summary.items, key = contextKey(), ds = S.dsId, body = processBody();
        const started = performance.now(), devices = new Map();
        let done = 0, failed = 0, unscored = 0, last = '', sampleFailure = null;
        for (const item of items) {
            if (S.stop || contextKey() !== key) break;
            const name = item.file_name || item.image_id;
            const prefix = `Ảnh ${done + 1}/${items.length} · ${name}`;
            try {
                const result = await processImageRequest(ds, item.image_id, body, text => ok('batch-status', `${prefix} · ${text}`));
                if (result.compute) {
                    last = `${name} · ${computeText(result.compute)}`;
                    const device = computeDevice(result.compute.device);
                    if (device) devices.set(device, (devices.get(device) || 0) + 1);
                    if (result.compute.fallback) body.compute_device = 'cpu';
                }
                if (processingFailed(result)) {
                    failed++;
                    sampleFailure ||= { ...scoringFailure(result), image_id: item.image_id };
                    message(`Không chấm được ${name}: ${processingMessage(result)}`, true);
                } else if (!aceIsScored(result)) unscored++;
            } catch (error) {
                failed++;
                sampleFailure ||= { stage: 'scoring', image_id: item.image_id, error_code: error.code || 'SCORING_FAILED', detail: error.message };
                message(`Không chấm được ${name}: ${error.message}`, true);
            }
            done++;
        }
        const total = Math.round(performance.now() - started);
        if (contextKey() !== key) return;
        invalidatePlan();
        await reloadSummary();
        if (S.cur) await openImage(S.cur.image_id, true);
        const counts = [...devices].map(([device, count]) => `${device} ${count} ảnh`).join(' · ');
        ok('batch-status', [
            `Đã xử lý ${done}/${items.length} ảnh`, `lỗi ${failed}`, unscored ? `chưa có điểm ${unscored}` : '',
            counts, `Tổng ${total.toLocaleString('vi-VN')} ms`, last ? `Lần cuối có số đo: ${last}` : '',
            S.stop ? 'đã dừng' : '', 'Chưa gửi CVAT.',
        ].filter(Boolean).join(' · '));
        if (sampleFailure) window.acvStudioFeedback?.detected(feedbackContext({
            ...sampleFailure, feature: 'Chấm toàn bộ', detail: `${failed}/${done} ảnh lỗi. Lỗi đầu tiên: ${sampleFailure.detail}`,
        }));
    }
    async function saveDraft(){const cur=S.cur;if(!cur?.result)throw Error('Chấm ảnh trước khi duyệt.');const dr=cur.draft;
        try{dr.reason=$('override-reason').value.trim();cur.saveIssue=logic.saveIssue(cur.result,dr);
            if(cur.saveIssue){renderSaveFeedback();
                if(cur.saveIssue.kind==='reason')$('override-reason').focus();
                else $('draft-save-feedback').scrollIntoView({block:'nearest'});
                throw Error(cur.saveIssue.message);}
            const saved=await api('/m31/ace/ds/'+S.dsId+'/item/'+encodeURIComponent(cur.image_id)+'/draft',json('PUT',logic.draftBody(cur.result,dr,source())));
            if(saved.pending_edit_box_ids?.length)throw Error('Bản nháp vẫn còn box cần xử lý gợi ý sửa.');
            dr.dirty=false;dr.saved=true;invalidatePlan();await reloadSummary();renderImage();message('Đã duyệt bản nháp. Chưa gửi nhãn sang CVAT.');
        }catch(error){cur.saveIssue ||= {kind:'server',message:error.message};renderSaveFeedback();throw error;}}
    async function previewSuggestions(multiple=false){if(!S.dsId)throw Error('Mở dataset trước.');
        if(multiple&&!(await dirtyAllowed()))return;
        const ids=multiple?($('suggestions-scope').value==='all'?S.summary.items.map(i=>i.image_id):[...S.order]):[S.cur?.image_id].filter(Boolean);
        if(!ids.length)throw Error('Không có ảnh trong phạm vi đang chọn.');
        const key=contextKey(),ds=S.dsId;
        const plan=await api('/m31/ace/ds/'+ds+'/suggestions',json('POST',{...processBody(),image_ids:ids,preserve_reviewed:multiple}));
        if(key!==contextKey())throw Error('Nguồn dữ liệu đã đổi; mở bản xem trước lại.');
        S.suggestionPlan=plan;S.suggestionContext=key;
        const summary=$('suggestions-summary');summary.replaceChildren();
        for(const [k,label] of [['keep','Giữ'],['edit_boxes','Sửa'],['exclude','Bỏ khỏi nháp'],['add','Thêm'],['sent','Box sẽ gửi']]){
            const card=el('div',null,{class:'suggestion-stat'});card.append(el('strong',plan.counts[k]),el('span',label));summary.appendChild(card);}
        const host=$('suggestions-list');host.replaceChildren();
        for(const row of plan.items){const line=el('article',null,{class:'suggestion-item','data-status':row.status});
            line.append(el('strong',row.file_name),el('p',row.status==='ready'?
                row.counts.original+' box gốc → '+row.counts.sent+' box trong nháp · '+row.counts.relabel+' đổi lớp · '+row.counts.resize+' chỉnh vị trí · '+row.body.route:row.reason));
            if(row.status==='ready')line.appendChild(el('button','Xem bản nháp',{type:'button',onclick:()=>run(async()=>{
                if(contextKey()!==S.suggestionContext)throw Error('Nguồn đã đổi, mở gợi ý lại.');
                if(S.cur?.image_id!==row.image_id){const opened=await openImage(row.image_id);if(opened===false)return;}
                if(S.cur.result?.result_id!==row.body.result_id)throw Error('Ảnh đã chấm lại, mở gợi ý lại.');
                S.cur.draft=logic.draftFromServer({...S.cur.result,draft:{...row.body,saved:false}});
                S.cur.draft.dirty=true;S.cur.active=null;S.cur.view=null;
                $('override-reason').value=row.body.override_reason;document.querySelector('input[name=view][value=draft]').checked=true;
                $('suggestions-dialog').close();invalidatePlan();renderImage();
                message('Đang xem bản nháp theo gợi ý PAL5. Kiểm tra rồi bấm Đồng ý & lưu; chưa ghi CVAT.');
            })}));
            host.appendChild(line);}
        $('suggestions-note').textContent=plan.ready_images+' ảnh sẽ được lưu · '+plan.preserved_images+' ảnh đã duyệt được giữ nguyên · '+plan.blocked_images+' ảnh chưa đủ điều kiện. '+
            (S.cur?.draft?.dirty?'Nếu đồng ý, bản nháp đang sửa của ảnh trong phạm vi này sẽ được thay bằng gợi ý PAL5. ':'')+plan.note;
        $('suggestions-note').classList.remove('err');
        $('btn-approve-suggestions').disabled=!plan.ready_images;
        $('suggestions-dialog').showModal();
    }
    async function approveSuggestions(){const plan=S.suggestionPlan;
        if(!plan||S.suggestionContext!==contextKey())throw Error('Bản xem trước không còn đúng nguồn dữ liệu.');
        const r=await api('/m31/ace/ds/'+S.dsId+'/suggestions/approve',json('POST',{plan_id:plan.plan_id,confirm:true}));
        $('suggestions-dialog').close();S.suggestionPlan=null;invalidatePlan();
        document.querySelector('input[name=view][value=draft]').checked=true;
        await reloadSummary();if(S.cur)await openImage(S.cur.image_id,true);
        message('Đã đồng ý và lưu '+r.saved+'/'+r.requested+' ảnh theo gợi ý PAL5. Chưa gửi CVAT.'+(r.saved<r.requested?' Có ảnh chưa lưu được; kiểm tra và duyệt lại.':''),r.saved<r.requested);
    }
    function renderApproval(){if(!S.summary)return;const items=S.summary.items,approved=items.filter(i=>i.sources[source()]?.draft_saved).length;
        $('approval-summary').textContent=approved+'/'+items.length+' ảnh đã được duyệt. Chỉ bản nháp bạn đã đồng ý và lưu mới được gửi.';
        renderTransferScope();}
    function baseScopeIds(){if(!S.summary)return [];const scope=$('scope').value;if(scope==='current')return S.cur?[S.cur.image_id]:[];
        if(scope==='filtered')return [...S.order];if(scope==='reviewed')return S.summary.items.filter(i=>i.sources[source()]?.draft_saved).map(i=>i.image_id);
        return S.summary.items.map(i=>i.image_id);}
    function scopeIds(){return baseScopeIds().filter(id=>!S.omittedTransfer.has(id));}
    function renderTransferScope(){const host=$('transfer-scope');host.replaceChildren();if(!S.summary)return;
        const ids=baseScopeIds();host.appendChild(el('h3','Chọn ảnh gửi · '+scopeIds().length+'/'+ids.length));
        for(const iid of ids){const it=S.summary.items.find(i=>i.image_id===iid),r=it.sources[source()];
            const row=el('div',null,{class:'transfer-scope-row'}),label=el('label'),check=el('input',null,{type:'checkbox','aria-label':'Gửi ảnh '+it.file_name});
            check.checked=!S.omittedTransfer.has(iid);check.disabled=S.busy;
            check.addEventListener('change',()=>{if(check.checked)S.omittedTransfer.delete(iid);else S.omittedTransfer.add(iid);invalidatePlan();renderTransferScope();});
            label.append(check,el('span',it.file_name));row.append(label,el('small',r?.draft_saved?(r.chosen_route || '')+' · '+r.n_sent+' box trong nháp':'Chưa duyệt — chưa gửi được'));
            row.appendChild(el('button','Xem nháp',{type:'button',onclick:()=>{if(S.busy)return;openImage(iid).then(opened=>{if(opened!==false){goStep('review');document.querySelector('input[name=view][value=draft]').checked=true;renderOverlay();}}).catch(report);}}));host.appendChild(row);}
        if(!ids.length)host.appendChild(el('p','Chưa có ảnh trong phạm vi này. Duyệt và lưu bản nháp trước.',{class:'helper'}));}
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
        $('cvat-connection').textContent=connectionText(r);}
    function requireTransferDestination(){if(($('cvat-url').value.trim().replace(/\/+$/,''))!==S.transfer.cvat_url.replace(/\/+$/,'') ||
            ($('cvat-org').value.trim() || null)!==(S.transfer.organization || null))
        throw Error('Chọn lại đúng máy chủ CVAT và organization của lần gửi trước khi đối soát/hoàn tác.');}
    function planSignature(){return JSON.stringify([contextKey(),cvatSettings(),$('cvat-auth-type').value,S.cvatAuthRevision,cvatTarget(),scopeIds(),$('skip-existing').checked]);}
    function unresolved(){return S.transfer&&!['verified','undone','failed'].includes(S.transfer.phase);}
    async function makePlan(){if(unresolved())throw Error('Có lần gửi chưa xác định kết quả. Bấm Kiểm tra kết quả gửi trước; không gửi lại.');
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
        host.appendChild(el('p',plan.counts.images+' ảnh · '+plan.counts.boxes_to_send+' box mới · '+(plan.counts.boxes_already_present || 0)+' box đã có sẽ bỏ qua · '+plan.counts.images_manual+' ảnh Manual · '+plan.counts.images_blocked+' ảnh bị chặn.'));
        for(const item of plan.items){const row=el('article',null,{class:'transfer-plan-item','data-status':item.status});
            row.append(el('strong',item.file_name+' · '+(item.route || 'Chưa có tuyến')),
                el('p',item.boxes.filter(b=>b.operation!=='skip_existing'&&!b.problem).length+' box mới · '+item.boxes.filter(b=>b.operation==='skip_existing').length+' box đã có'+(item.frame!=null?' · frame '+item.frame:'')));
            for(const p of item.problems)row.appendChild(el('p',p,{class:'err'}));
            const details=el('details');details.appendChild(el('summary','Nhãn sẽ áp dụng'));
            for(const b of item.boxes)details.appendChild(el('div',(b.problem?'Bị chặn':b.operation==='skip_existing'?'Đã có · giữ nguyên':'Thêm')+' · '+b.class_name+' · ['+b.xyxy.map(value).join(', ')+']'));
            row.appendChild(details);host.appendChild(row);}
        host.appendChild(el('p',plan.ready?'Bản gửi hợp lệ. Tích xác nhận bên dưới khi bạn đồng ý.':'Còn mục bị chặn; sửa và kiểm tra lại.',{class:plan.ready?'note':'err'}));refreshApplyButton();}
    function refreshApplyButton(){$('btn-apply').disabled=S.busy||!S.planReady||!$('confirm-transfer').checked||S.planKey!==planSignature()||unresolved();
        $('btn-apply').textContent=S.busy&&unresolved()?'Đang gửi / xác minh…':'Xác nhận gửi sang CVAT ↗';}
    function persistTransfer(){if(S.transfer)localStorage.setItem('ace_web_transfer_'+S.transfer.dataset_id,JSON.stringify(S.transfer));}
    function refreshJournalButtons(){const phase=S.journal?.phase;
        $('btn-reconcile').disabled=S.busy||!S.transfer;
        $('btn-undo').disabled=S.busy||phase!=='verified'||!S.journal?.created?.length;}
    function showJournal(j){S.journal=j;if(S.transfer){S.transfer.phase=j.phase;persistTransfer();}const host=$('apply-status');host.replaceChildren();
        const phase={intent:'Đang chuẩn bị bản gửi',task_created:'Đã tạo Task · đang tải ảnh',processing_images:'CVAT đang xử lý ảnh',pending:'Đang gửi và đọc lại nhãn',
            verified:'✓ Đã gửi và đọc lại xác minh',undone:'Đã hoàn tác',undo_pending:'Đang hoàn tác',undo_unknown:'Chưa xác định hoàn tác — cần đối soát',unknown:'Chưa xác định kết quả — cần kiểm tra lại',failed:'Gửi không thành công'}[j.phase] || 'Trạng thái: '+j.phase;
        host.appendChild(el('strong',phase));if(j.message)host.appendChild(el('p',j.message));
        if(j.counts)host.appendChild(el('p',j.counts.verified_new+' box mới đã xác minh · '+j.counts.already_present+' box có sẵn được giữ nguyên.'));
        const task=j.task_id || j.target?.task_id,job=j.target?.job_id || j.job_ids?.[0];
        if(task){const link=el('a',job?'Mở Job #'+job+' trên CVAT ↗':'Mở Task #'+task+' trên CVAT ↗',{href:(S.transfer?.cvat_url || $('cvat-url').value).replace(/\/$/,'')+'/tasks/'+task+(job?'/jobs/'+job:''),target:'_blank',rel:'noopener noreferrer'});host.appendChild(link);}
        if(['unknown','undo_unknown'].includes(j.phase))message('Kết quả chưa rõ. Bấm Kiểm tra kết quả gửi để đối soát, không gửi lại mù.',true);
        refreshApplyButton();refreshJournalButtons();}
    async function applyPlan(){if(!S.planReady||!S.plan||!$('confirm-transfer').checked||S.planKey!==planSignature())throw Error('Kiểm tra bản gửi và tích xác nhận trước.');
        const p=S.plan,where=p.target.mode==='existing_job'?'Job #'+p.target.job_id:'Task mới “'+p.target.task_name+'”';
        if(!(await window.acvConfirm('Gửi '+p.counts.boxes_to_send+' box đã duyệt sang '+where+' trên '+p.cvat_url+'? Annotation đã có được giữ nguyên.', { title: 'Gửi nhãn sang CVAT', okText: 'Gửi sang CVAT' })))return;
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
                'Yêu cầu bị từ chối trước khi ghi. Sửa nguyên nhân và kiểm tra bản gửi lại.':'Mất phản hồi sau yêu cầu gửi. Bấm kiểm tra kết quả; không gửi lại.'});}throw error;}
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
        }else if(journal.phase==='verified' && stage!=='undo' && S.summary?.items.some(item=>item.sources[source()]?.scored)){
            window.acvStudioFeedback?.offer(context);
        }
    }
    async function undo(){if(!S.transfer)throw Error('Chưa có lần gửi để hoàn tác.');
        requireTransferDestination();
        if(!(await window.acvConfirm('Chỉ xóa các shape do lần gửi này tạo và còn nguyên. Task và annotation khác được giữ. Tiếp tục?', { title: 'Hoàn tác lần gửi CVAT', okText: 'Tiếp tục xoá', danger: true })))return;
        const journal=await api('/m31/ace/ds/'+S.transfer.dataset_id+'/cvat/undo',json('POST',{cvat_url:S.transfer.cvat_url,organization:S.transfer.organization || null,plan_id:S.transfer.plan_id},cvatHeaders()));
        showJournal(journal);transferFeedback(journal,'undo');}
    async function changeSourceOrMethod(oldKey){const [oldSource,oldMethod,oldPipeline]=oldKey;
        if(!(await dirtyAllowed())){$('source').value=oldSource;$('scoring-method').value=oldMethod;$('prelabel-pipeline').value=oldPipeline;return;}
        syncPipeline();
        invalidatePlan();S.cur?.viewport?.destroy();S.cur=null;$('sec-image').hidden=true;await reloadSummary();
        if(S.order.length)await openImage(S.order[0],true);}
    let previousChoice=[source(),selectedMethod(),pipeline()];
    for(const id of ['source','scoring-method','prelabel-pipeline'])$(id).addEventListener('change',()=>run(async()=>{await changeSourceOrMethod(previousChoice);previousChoice=[source(),selectedMethod(),pipeline()];}));
    for(const b of document.querySelectorAll('[data-step]'))b.addEventListener('click',()=>{if(!S.busy)goStep(b.dataset.step);});
    for(const b of document.querySelectorAll('[data-open-import]'))b.addEventListener('click',()=>goStep('import'));
    $('btn-transfer').addEventListener('click',()=>goStep('transfer'));$('btn-back-review').addEventListener('click',()=>goStep('review'));
    $('profile').addEventListener('change',()=>{S.profile=$('profile').value;preflight().catch(report);});
    for(const kind of ['image','annotation']){
        const input=$(kind+'-files'),zone=$(kind+'-drop-zone');
        input.addEventListener('change',()=>{addFiles(kind,input.files);input.value='';});
        for(const type of ['dragenter','dragover'])zone.addEventListener(type,e=>{e.preventDefault();zone.classList.add('drag-over');});
        zone.addEventListener('dragleave',()=>zone.classList.remove('drag-over'));
        zone.addEventListener('drop',e=>{e.preventDefault();zone.classList.remove('drag-over');addFiles(kind,e.dataTransfer.files);});
    }
    guard('btn-preflight',preflight);guard('btn-upload',upload);guard('btn-open',()=>openDataset($('ds-list').value));
    guard('btn-check-models',preflight);guard('btn-import-cvat',importCvat);
    guard('btn-export',async()=>{
        if(!S.dsId)throw Error('Mở bộ dữ liệu trước.');
        if($('export-part').value==='draft'&&S.cur?.draft?.dirty)throw Error('Lưu bản nháp đã duyệt trước khi xuất.');
        const query=new URLSearchParams({...processBody(),part:$('export-part').value});
        const r=await fetch('/m31/ace/ds/'+S.dsId+'/export?'+query);
        if(!r.ok){const body=await r.json();throw Error(body.detail?.message || 'Không xuất được dữ liệu.');}
        const url=URL.createObjectURL(await r.blob()),a=el('a',null,{href:url,download:r.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || 'ace_export'});
        a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
    guard('btn-process',processCurrent);guard('btn-process-all',processAll);guard('btn-save-draft',saveDraft);
    guard('btn-suggestions',()=>previewSuggestions(false));guard('btn-batch-suggestions',()=>previewSuggestions(true));
    guard('btn-approve-suggestions',approveSuggestions);guard('btn-check-cvat',checkCvat);
    for(const id of ['btn-close-suggestions','btn-cancel-suggestions'])$(id).addEventListener('click',()=>{if(!S.busy)$('suggestions-dialog').close();});
    $('suggestions-dialog').addEventListener('cancel',e=>{if(S.busy)e.preventDefault();});
    guard('btn-save-next',async()=>{await saveDraft();const index=S.order.indexOf(S.cur.image_id),next=S.order[index+1];
        if(next)await openImage(next,true);else message('Đã lưu ảnh cuối trong danh sách. Bạn có thể chuyển sang bước gửi CVAT.');});
    guard('btn-plan',makePlan);guard('btn-apply',applyPlan);guard('btn-reconcile',reconcile);guard('btn-undo',undo);
    $('btn-stop').addEventListener('click',()=>{S.stop=true;message('Sẽ dừng sau ảnh đang xử lý.');});
    $('filter').addEventListener('change',()=>{renderDataset();invalidatePlan();});
    for(const id of ['image-search','class-filter','hint-filter','image-sort'])$(id).addEventListener(id==='image-search'?'input':'change',()=>{renderDataset();invalidatePlan();if(S.cur)renderImage();});
    $('box-filter').addEventListener('change',renderBoxes);
    $('btn-next-review').addEventListener('click',()=>{if(S.busy)return;
        const pending=S.order.filter(id=>!S.summary.items.find(i=>i.image_id===id)?.sources[source()]?.draft_saved);
        const current=pending.indexOf(S.cur?.image_id),id=pending[(current+1)%pending.length];
        if(id)openImage(id).catch(report);else message('Các ảnh trong bộ lọc đã được duyệt.');});
    $('btn-next-box').addEventListener('click',()=>{if(S.busy||!S.cur?.result)return;
        const boxes=S.cur.result.decision.boxes.filter(b=>b.decision!=='keep'||b.requires_edit_review);
        const index=boxes.findIndex(b=>b.box_id===S.cur.active),b=boxes[(index+1)%boxes.length];
        if(b)focusBox(b.box_id,S.cur.draft.edits[b.box_id]?.xyxy || b.xyxy);else message('Không có box nào đang bị cảnh báo.');});
    $('btn-review-pending').addEventListener('click',()=>{if(S.busy||!S.cur?.result)return;
        const id=logic.pendingRepairs(S.cur.result,S.cur.draft)[0];if(!id)return;
        $('box-filter').value='';renderBoxes();focusBox(id);
        const row=[...document.querySelectorAll('#boxes [data-box-id]')].find(n=>n.dataset.boxId===id);
        row?.scrollIntoView({block:'center'});row?.querySelector('button')?.focus({preventScroll:true});});
    for(const b of document.querySelectorAll('[data-route]'))b.addEventListener('click',()=>{if(S.busy||!S.cur?.draft)return;logic.setRoute(S.cur.result.decision,S.cur.draft,b.dataset.route);touch();});
    $('route').addEventListener('change',()=>{if(S.cur&&!S.busy){logic.setRoute(S.cur.result.decision,S.cur.draft,$('route').value);touch();}});
    $('override-reason').addEventListener('input',()=>{if(S.cur?.draft&&!S.busy){S.cur.draft.reason=$('override-reason').value;S.cur.draft.dirty=true;S.cur.draft.saved=false;
        if(S.cur.saveIssue?.kind==='reason'&&S.cur.draft.reason.trim())S.cur.saveIssue=null;
        invalidatePlan();renderSaveFeedback();$('draft-status').textContent='Bản nháp có thay đổi, chưa duyệt.';}});
    $('btn-reset-draft').addEventListener('click',()=>run(async()=>{if(!S.cur?.result)return;
        if(!(await window.acvConfirm('Bỏ các thay đổi trong bản nháp ảnh này và khôi phục gợi ý? Nhãn gốc vẫn được giữ.', { title: 'Khôi phục gợi ý', okText: 'Khôi phục', danger: true })))return;
        await api('/m31/ace/ds/'+S.dsId+'/item/'+encodeURIComponent(S.cur.image_id)+'/draft?source='+source(),{method:'DELETE'});
        invalidatePlan();await openImage(S.cur.image_id,true);await reloadSummary();}));
    $('btn-show-original').addEventListener('click',()=>{if(S.cur?.draft){S.cur.draft.showOriginal=!S.cur.draft.showOriginal;renderImage();}});
    for(const [id,delta] of [['btn-prev',-1],['btn-next',1]])$(id).addEventListener('click',()=>{if(S.busy)return;const idx=S.order.indexOf(S.cur?.image_id),next=S.order[idx+delta];if(next)openImage(next).catch(report);});
    for(const n of document.querySelectorAll('input[name="view"]'))n.addEventListener('change',renderOverlay);
    for(const id of ['show-labels','focus-only','show-excluded'])$(id).addEventListener('change',renderOverlay);
    $('clear-focus').addEventListener('click',()=>{if(S.cur){S.cur.active=null;renderOverlay();}});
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
    $('confirm-transfer').addEventListener('change',refreshApplyButton);
    window.addEventListener('beforeunload',e=>{if(S.cur?.draft?.dirty){e.preventDefault();e.returnValue='';}});
    const initialStudio = boot().then(()=>{document.body.dataset.aceReady='true';}).catch(error=>{document.body.dataset.aceReady='error';report(error);return false;});
    window.acvPageLoad?.track(initialStudio);
})(typeof window!=='undefined'?window:globalThis);
