"""Small, bounded geometric calibration in the predicted eye coordinate frame."""
import numpy as np


def validate_calibration(model):
    if model.get('schema_version')!=1 or not isinstance(model.get('parts'),dict): return False
    for name,parameters in model['parts'].items():
        if name not in LAYOUT or not isinstance(parameters,dict): return False
        for key,low,high in [('x_scale',0.80,1.25),('y_scale',0.80,1.30),('x_offset',-0.18,0.18),('y_offset',-0.25,0.25)]:
            value=parameters.get(key)
            if not isinstance(value,(float,int)) or not np.isfinite(value) or not low<=value<=high: return False
    return True

LAYOUT = {
    'longmaytrai': (list(range(17,22)), list(range(5))),
    'longmayphai': (list(range(22,27)), list(range(5))),
    'songmui': (list(range(27,31)), [0,1,2,5]),
    'mattrai': (list(range(36,42)), [0,13,11,8,5,3]),
    'matphai': (list(range(42,48)), [0,13,11,8,5,3]),
    'moingoai': (list(range(48,60)), [0,2,4,5,6,8,10,12,14,15,16,18]),
    'moitrong': (list(range(60,68)), [0,3,5,7,10,13,15,17]),
}


def part_slices():
    start=0
    for name,(truth_indices,_) in LAYOUT.items():
        yield name,slice(start,start+len(truth_indices))
        start+=len(truth_indices)


def eye_frame(points):
    left=np.mean(points[14:20],axis=0)
    right=np.mean(points[20:26],axis=0)
    delta=right-left
    scale=float(np.linalg.norm(delta))
    if scale<8: return None
    horizontal=delta/scale
    vertical=np.array([-horizontal[1],horizontal[0]])
    return np.stack([horizontal,vertical]),scale


def transform_part(points,center,frame,parameters):
    axes,scale=frame
    local=(points-center) @ axes.T / scale
    corrected=local*np.array([parameters['x_scale'],parameters['y_scale']]) + np.array([parameters['x_offset'],parameters['y_offset']])
    return corrected @ axes * scale + center


def calibrate_common_points(points,model):
    points=np.asarray(points,dtype=float)
    frame=eye_frame(points)
    if frame is None: return points.copy()
    result=points.copy()
    for name,selection in part_slices():
        parameters=model.get('parts',{}).get(name)
        if parameters:
            result[selection]=transform_part(points[selection],points[selection].mean(axis=0),frame,parameters)
    return result


def apply_face_calibration(face, model, max_displacement: float = 25.0):
    common_parts = []
    for name, (_, indices) in LAYOUT.items():
        if name in face and face[name]:
            pts = np.asarray(face[name], dtype=float).reshape(-1, 2)
            safe_idx = [i for i in indices if i < len(pts)]
            if safe_idx:
                common_parts.append(pts[safe_idx])
    if not common_parts:
        return face
    common = np.concatenate(common_parts)
    frame = eye_frame(common)
    if frame is None:
        return face
    result = {**face}
    for name, (_, indices) in LAYOUT.items():
        parameters = model.get('parts', {}).get(name)
        if parameters and name in face and face[name]:
            points = np.asarray(face[name], dtype=float).reshape(-1, 2)
            safe_idx = [i for i in indices if i < len(points)]
            anchor = points[safe_idx].mean(axis=0) if safe_idx else points.mean(axis=0)
            corrected = transform_part(points, anchor, frame, parameters)
            # Khống chế độ dịch tối đa (clamped displacement) để mốc không bị giật lệch khỏi vùng giải phẫu
            disp = corrected - points
            norm = np.linalg.norm(disp, axis=1, keepdims=True)
            scale = np.where(norm > max_displacement, max_displacement / np.maximum(norm, 1e-6), 1.0)
            clamped = points + disp * scale
            result[name] = np.round(clamped, 1).reshape(-1).tolist()
    result['calibration_applied'] = True
    return result


def fit_calibration(records):
    """Fit four regularized parameters per part, using calibration records only."""
    usable=[record for record in records if record.get('split')=='calibration' and record['detected'] and eye_frame(np.asarray(record['prediction'])) is not None]
    if len(usable)<5: raise ValueError('At least five matched calibration images are required')
    model={'schema_version':1,'fit_images':len(usable),'normalization':'predicted eye-center distance','parts':{}}
    model['fit_image_names']=[record.get('image') for record in usable]
    for name,selection in part_slices():
        sources,targets=[],[]
        for record in usable:
            predicted=np.asarray(record['prediction'])
            truth=np.asarray(record['truth'])
            axes,scale=eye_frame(predicted)
            center=predicted[selection].mean(axis=0)
            sources.extend((predicted[selection]-center) @ axes.T/scale)
            targets.extend((truth[selection]-center) @ axes.T/scale)
        sources,targets=np.asarray(sources),np.asarray(targets)
        parameters={}
        for dimension,prefix in enumerate(['x','y']):
            design=np.stack([sources[:,dimension],np.ones(len(sources))],axis=1)
            design=np.vstack([design,[[1.0,0.0],[0.0,np.sqrt(20.0)]]])
            target=np.concatenate([targets[:,dimension],[1.0,0.0]])
            factor,offset=np.linalg.lstsq(design,target,rcond=None)[0]
            parameters[prefix+'_scale']=float(np.clip(factor,0.85,1.15))
            parameters[prefix+'_offset']=float(np.clip(offset,-0.08,0.08))
        before=float(np.mean(np.linalg.norm(sources-targets,axis=1)))
        adjusted=sources*np.array([parameters['x_scale'],parameters['y_scale']])+np.array([parameters['x_offset'],parameters['y_offset']])
        after=float(np.mean(np.linalg.norm(adjusted-targets,axis=1)))
        if after<before*0.98:
            model['parts'][name]=parameters
    return model
