"""Validate multipart and extension-proxy JSON requests through the same rules."""
import json
import math
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictStr, ValidationError, field_validator


class InferenceOptions(BaseModel):
    model_name: StrictStr = 'auto'
    model_a: StrictStr = 'yolo11m.pt'
    model_b: StrictStr = 'vinai_vehicle_best.pt'
    task: StrictStr = 'detect'
    task_a: StrictStr = 'detect'
    task_b: StrictStr = 'detect'
    conf: float = Field(0.20, ge=0, le=1, allow_inf_nan=False)
    iou: float = Field(0.65, ge=0, le=1, allow_inf_nan=False)
    imgsz: int | None = Field(None, gt=0)  # None -> per-model default (detector registry, else 1280)
    frame_number: int = Field(0, ge=0)
    minimize_points: bool = True
    parallel_pass: bool = False
    label_mapping: str | list | dict | None = None
    guideline: dict[str, Any] = Field(default_factory=dict)

    @field_validator('guideline', mode='before')
    @classmethod
    def parse_guideline(cls, value):
        if value is None or value == '':
            return {}
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError as error:
                raise ValueError('guideline must be a JSON object') from error
        if not isinstance(value, dict):
            raise ValueError('guideline must be an object')
        value = dict(value)
        for key in ('min_box_area', 'border_margin'):
            if key in value:
                try:
                    number = float(value[key])
                except (TypeError, ValueError) as error:
                    raise ValueError(f'{key} must be a finite non-negative number') from error
                if not math.isfinite(number) or number < 0:
                    raise ValueError(f'{key} must be a finite non-negative number')
                value[key] = number
        return value


async def parse_prediction_request(request, file, defaults, decode_file, decode_base64):
    body = {}
    values = dict(defaults)
    if file is None:
        try:
            body = await request.json()
        except (ValueError, UnicodeError) as error:
            raise HTTPException(400, detail='Malformed JSON request.') from error
        if not isinstance(body, dict):
            raise HTTPException(422, detail='Request body must be a JSON object.')
        values.update({key: value for key, value in body.items() if key in InferenceOptions.model_fields})
    try:
        options = InferenceOptions.model_validate(values)
    except ValidationError as error:
        raise HTTPException(422, detail=json.loads(error.json(include_url=False))) from error
    try:
        if file is not None:
            image = decode_file(await file.read())
        else:
            encoded = body.get('image_base64')
            if encoded is None:
                raise HTTPException(400, detail='No image provided.')
            if not isinstance(encoded, str):
                raise HTTPException(422, detail='image_base64 must be a string.')
            image = decode_base64(encoded)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(400, detail='Invalid or undecodable image data.') from error
    return options, image
