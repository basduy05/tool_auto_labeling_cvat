"""BBox API routes with common validation for forms and extension-proxy JSON."""


def bind(_autocvat):
    @_autocvat.app.get('/models/evaluate')
    def evaluate_models(task: str = 'detect', labels: _autocvat.Optional[str] = None):
        """Installed BBox model metadata; does not measure model accuracy."""
        _autocvat.require_model_feature('', task)
        installed = _autocvat.get_installed_models()
        recommended = 'bdd10_best.pt' if 'bdd10_best.pt' in installed else (installed[0] if installed else None)
        models = [{'model': item['name'], 'is_available': bool(item['installed']), 'task': 'detect',
                   'title': item.get('title') or item['name'], 'status': item.get('status', 'stable')}
                  for item in _autocvat.get_model_catalog()]
        return {'recommended_model': recommended, 'recommendation_reason': 'Installed BBox weights only; no accuracy estimate.',
                'hardware': 'cuda:0' if _autocvat.torch.cuda.is_available() else 'cpu', 'models': models}

    @_autocvat.app.post('/load_model')
    def preload_model(
        model_name: str = _autocvat.Form(_autocvat.DEFAULT_MODEL_NAME),
        strict: bool = _autocvat.Form(False),
        expected_sha256: _autocvat.Optional[str] = _autocvat.Form(None),
    ):
        _autocvat.require_model_feature(model_name)
        try:
            _, identity = _autocvat.load_model_with_identity(model_name, strict=strict, expected_sha256=expected_sha256)
            return {'status': 'success', 'message': f"Model '{identity['model_resolved']}' loaded successfully.", **identity}
        except _autocvat.ModelWeightsNotFoundError as error:
            raise _autocvat.HTTPException(404, detail=str(error)) from error
        except _autocvat.ModelIdentityMismatchError as error:
            raise _autocvat.HTTPException(409, detail=str(error)) from error
        except _autocvat.HTTPException:
            raise
        except Exception as error:
            raise _autocvat.HTTPException(500, detail=str(error)) from error

    async def read_options(request, file, defaults):
        return await _autocvat.parse_prediction_request(request, file, defaults,
            _autocvat.decode_image_bytes, _autocvat.decode_base64_image)

    def inference_arguments(options, image, model, task):
        _autocvat.require_model_feature(model, task)
        mapping, names = _autocvat.parse_label_mapping_data(options.label_mapping)
        model_name = 'bdd10_best.pt' if model in ('auto', '') else model
        imgsz = options.imgsz if options.imgsz is not None else _autocvat.detector_registry.default_imgsz(model_name)
        return dict(img=image, model_name=model_name,
            task=task, conf=options.conf, iou=options.iou, imgsz=imgsz,
            minimize_points=options.minimize_points, frame_number=options.frame_number,
            parsed_mapping=mapping, name_to_cvat_id=names, guideline_rules=options.guideline)

    @_autocvat.app.post('/predict')
    async def predict_frame(
        request: _autocvat.Request,
        file: _autocvat.Optional[_autocvat.UploadFile] = _autocvat.File(None),
        model_name: str = _autocvat.Form('auto'),
        task: str = _autocvat.Form('detect'),
        conf: float = _autocvat.Form(0.20),
        iou: float = _autocvat.Form(0.65),
        imgsz: _autocvat.Optional[int] = _autocvat.Form(None),
        minimize_points: bool = _autocvat.Form(True),
        frame_number: int = _autocvat.Form(0),
        default_label_id: _autocvat.Optional[int] = _autocvat.Form(None),
        label_mapping: _autocvat.Optional[str] = _autocvat.Form(None),
        guideline: _autocvat.Optional[str] = _autocvat.Form(None),
        parallel_pass: bool = _autocvat.Form(False),
    ):
        """Single-model BBox inference; invalid inputs fail before model execution."""
        started = _autocvat.time.time()
        options, image = await read_options(request, file, dict(model_name=model_name, task=task, conf=conf,
            iou=iou, imgsz=imgsz, minimize_points=minimize_points, frame_number=frame_number,
            label_mapping=label_mapping, guideline=guideline, parallel_pass=parallel_pass))
        arguments = inference_arguments(options, image, options.model_name, options.task)
        result = (await _autocvat.run_in_threadpool(_autocvat.execute_model_inference, **arguments)
                  if options.parallel_pass else _autocvat.execute_model_inference(**arguments))
        result['timing']['total_ms'] = round((_autocvat.time.time()-started)*1000, 1)
        return result

    @_autocvat.app.post('/predict_ab')
    async def predict_ab_models(
        request: _autocvat.Request,
        file: _autocvat.Optional[_autocvat.UploadFile] = _autocvat.File(None),
        model_a: str = _autocvat.Form('yolo11m.pt'),
        model_b: str = _autocvat.Form('vinai_vehicle_best.pt'),
        task_a: str = _autocvat.Form('detect'),
        task_b: str = _autocvat.Form('detect'),
        conf: float = _autocvat.Form(0.20),
        iou: float = _autocvat.Form(0.65),
        imgsz: _autocvat.Optional[int] = _autocvat.Form(None),
        frame_number: int = _autocvat.Form(0),
        label_mapping: _autocvat.Optional[str] = _autocvat.Form(None),
        guideline: _autocvat.Optional[str] = _autocvat.Form(None),
    ):
        """Compare two detectors; fusion only suppresses boxes of the same class."""
        started = _autocvat.time.time()
        options, image = await read_options(request, file, dict(model_a=model_a, model_b=model_b,
            task_a=task_a, task_b=task_b, conf=conf, iou=iou, imgsz=imgsz, frame_number=frame_number,
            label_mapping=label_mapping, guideline=guideline))
        arguments_a = inference_arguments(options, image, options.model_a, options.task_a)
        arguments_b = inference_arguments(options, image, options.model_b, options.task_b)
        result_a = _autocvat.execute_model_inference(**arguments_a)
        result_b = _autocvat.execute_model_inference(**arguments_b)
        ensemble = list(result_a['shapes'])
        for shape in result_b['shapes']:
            points = shape.get('points')
            if not points or len(points) != 4:
                ensemble.append(shape)
                continue
            area = max(0, points[2]-points[0]) * max(0, points[3]-points[1])
            if area <= 0:
                continue
            duplicate = False
            for existing in ensemble:
                if shape.get('label_id') is None or shape.get('label_id') != existing.get('label_id'):
                    continue
                other = existing.get('points')
                if not other or len(other) != 4:
                    continue
                other_area = max(0, other[2]-other[0]) * max(0, other[3]-other[1])
                intersection = max(0, min(points[2], other[2])-max(points[0], other[0])) * max(0, min(points[3], other[3])-max(points[1], other[1]))
                union = area + other_area - intersection
                if (union > 0 and intersection/union > 0.45) or intersection/area > 0.65:
                    duplicate = True
                    break
            if not duplicate:
                ensemble.append(dict(shape))
        return {'status': 'success', 'frame_number': options.frame_number,
            'total_ms': round((_autocvat.time.time()-started)*1000, 1),
            'model_a': {'name': arguments_a['model_name'], 'detected_count': len(result_a['shapes']),
                        'inference_ms': result_a['timing']['inference_ms'], 'shapes': result_a['shapes']},
            'model_b': {'name': arguments_b['model_name'], 'detected_count': len(result_b['shapes']),
                        'inference_ms': result_b['timing']['inference_ms'], 'shapes': result_b['shapes']},
            'ensemble': {'name': f"Hợp nhất ({arguments_a['model_name']} + {arguments_b['model_name']})",
                         'detected_count': len(ensemble), 'shapes': ensemble}}

    return {'evaluate_models': evaluate_models, 'preload_model': preload_model,
            'predict_frame': predict_frame, 'predict_ab_models': predict_ab_models}
