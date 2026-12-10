"""Build controlled annotation-error demos from existing image bytes and prelabels.
Reference predictions are from a separate model, never GT. No CVAT writes.
"""
import copy
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from autocvat.services import annotation_review as A
from autocvat.services import live_prelabel as LP

ROOT=Path(__file__).resolve().parents[2]


def build():
    source=ROOT/'data/local/ace_demo_pack_20261210'
    evidence=ROOT/'data/local/xml_edit_test_20261210'
    dest=ROOT/'data/local/ACE_XML_Test_v3_20261210'
    if dest.exists():
        raise SystemExit('Output exists; preserve it and choose a new output before rebuilding.')
    dest.mkdir(parents=True)
    xml=ET.parse(source/'demo_pool10_prelabels.xml').getroot()
    base=copy.deepcopy(next(im for im in xml.findall('image') if im.get('name')=='0456775a-ec5c4ec4.jpg'))
    data=(source/'demo_pool10'/base.get('name')).read_bytes()
    refs=json.loads((evidence/'0456775a-ec5c4ec4_separate_reference.json').read_text(encoding='utf-8'))['prediction']
    ident=json.loads((evidence/'reference_identity.json').read_text(encoding='utf-8'))
    cfg=json.loads((ROOT/'configs/annotation_review_v1.json').read_text(encoding='utf-8'))
    classes=[c['name'] for c in json.loads((source/'labels_cvat_raw.json').read_text(encoding='utf-8'))]
    boxes=base.findall('box')
    def xy(b):return [float(b.get(k)) for k in ('xtl','ytl','xbr','ybr')]
    # Choose an original large car whose location/class the different model also sees.
    target=next(i for i,b in enumerate(boxes) if b.get('label')=='car' and
        any(r['class_name']=='car' and LP.iou_matrix([xy(b)],[r['xyxy']])[0,0]>.85 for r in refs))
    blank=None
    allxy=[xy(b) for b in boxes]+[r['xyxy'] for r in refs]
    for y in range(30,300,30):
        for x in range(30,1200,30):
            candidate=[x,y,x+25,y+25]
            if LP.iou_matrix([candidate],allxy).max()<.01:
                blank=candidate;break
        if blank:break
    assert blank is not None
    cases=[('01_original','Nhãn gốc, chưa tiêm lỗi'),('02_wrong_class','Sai tên lớp, giữ nguyên tọa độ'),
           ('03_wrong_position','Lệch vị trí, giữ nguyên lớp'),('04_duplicate','Thêm một box trùng'),
           ('05_missing','Bỏ một box có đối chứng'),('06_spurious','Thêm một box vào vùng trống'),
           ('07_manual','Chỉ giữ một box không có đối chứng'),('08_both','Sai lớp và lệch vị trí')]
    tree=ET.Element('annotations');ET.SubElement(tree,'version').text='1.1'
    expected=[]
    with zipfile.ZipFile(dest/'images.zip','w',compression=zipfile.ZIP_STORED) as archive:
        for idx,(key,title) in enumerate(cases):
            im=copy.deepcopy(base);im.set('id',str(idx));im.set('name',key+'.jpg')
            b=im.findall('box')[target]
            if key in ('02_wrong_class','08_both'):b.set('label','train')
            if key in ('03_wrong_position','08_both'):
                coords=xy(b);shift=.22*(coords[2]-coords[0]);b.set('xtl',str(coords[0]+shift));b.set('xbr',str(coords[2]+shift))
            if key=='04_duplicate':im.append(copy.deepcopy(b))
            if key=='05_missing':im.remove(b)
            if key in ('06_spurious','07_manual'):
                if key=='07_manual':
                    for child in list(im):im.remove(child)
                ET.SubElement(im,'box',dict(label='car',**dict(zip(('xtl','ytl','xbr','ybr'),map(str,blank)))))
            tree.append(im);archive.writestr(im.get('name'),data)
            ann={'boxes':[{'box_id':f'{key}:ann:{i:04d}','class_name':v.get('label'),'label_raw':v.get('label'),
                          'xyxy':xy(v),'confidence':None} for i,v in enumerate(im.findall('box'))]}
            result=A.assess({'image_id':key,'width':1280,'height':720},ann,refs,classes,cfg,
                {'checkpoint_sha256':ident['sha256'],'full_auto_allowed':False,'supported_classes':ident['supported_classes']})
            expected.append({'file':im.get('name'),'case':title,'target_original_index':target,
                'target_original_xyxy':xy(boxes[target]),'route':result['decision']['route'],
                'actions':dict(Counter(b['suggested_action'] for b in result['decision']['boxes'])),
                'target_suggestion':result['decision']['boxes'][target].get('suggested_edit') if key not in ('05_missing','07_manual') else None,
                'n_boxes':len(ann['boxes']),'n_missing_candidates':len(result['missing_candidates']),
                'note':'Expected behavior against this fixed critic, not human GT or an accuracy result.'})
    ET.indent(tree)
    (dest/'annotations_test.xml').write_bytes(ET.tostring(tree,encoding='utf-8',xml_declaration=True))
    (dest/'labels_cvat_raw.json').write_bytes((source/'labels_cvat_raw.json').read_bytes())
    (dest/'expected_results.json').write_text(json.dumps(expected,ensure_ascii=False,indent=2),encoding='utf-8')
    provenance={'source_image':base.get('name'),'source_image_sha256':hashlib.sha256(data).hexdigest(),
        'critic_sha256':ident['sha256'],'critic_source':ident['source_model'], 'critic_predictions_are_gt':False,
        'images_are_8_byte_identical_copies':True,'purpose':'Controlled behavior demo, not independent validation',
        'GT_used_for_scoring':False,'CVAT_writes':0}
    (dest/'provenance.json').write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'folder':str(dest),'cases':expected},ensure_ascii=False))
    return dest


if __name__=='__main__':build()
