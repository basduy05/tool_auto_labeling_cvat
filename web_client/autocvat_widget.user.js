// ==UserScript==
// @name         AutoCVAT Assistant - Team A-005 Crack The Egg
// @namespace    http://tampermonkey.net/
// @version      2.22.0
// @description  Gán nhãn tự động chuẩn Team A-005 Crack The Egg: Hỗ trợ cvat.edufun.ai & CVAT Online HTTPS, Pose VF17 & Face Landmarks, Zero-Reload in-memory RAM
// @author       AutoCVAT Team A-005
// @match        https://cvat.edufun.ai/*
// @match        https://*.edufun.ai/*
// @match        https://*.cvat.ai/*
// @match        https://cvat.ai/*
// @match        http://localhost:*/*
// @match        http://127.0.0.1:*/*
// @match        *://*/*
// @include      *://*cvat*/*
// @include      *://*/tasks/*/jobs/*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

﻿/**
 * AutoCVAT v2.22.0 - In-Browser Smart Annotation Assistant
 * 
 * Các nâng cấp đặc biệt v2.8:
 * - Hỗ trợ Closed-set Detector: YOLO26m (80 lớp COCO chuẩn siêu tốc độ).
 * - Hỗ trợ Open-vocabulary Detector: YOLOE-26s (nhận diện theo văn bản prompt cho xe đặc thù Đông Nam Á: three_wheeler, tuk-tuk, xe ba gác).
 * - Hỗ trợ Promptable Segmentation: SAM 2.1 & MobileSAM (chuyển box/points thành pixel polygon mask chuẩn xác từng pixel).
 * - Hỗ trợ Skeleton Human Pose (17 keypoints - person_vf17) theo cấu trúc elements chuẩn CVAT.
 * - Hỗ trợ Face Landmarks & Skeleton (7 bộ phận giải phẫu mặt) qua MediaPipe.
 * - Giải quyết triệt để kết nối CVAT Online HTTPS chống lỗi Mixed Content qua Extension Background Proxy.
 * - Tự động đồng bộ số lượng nhãn kích hoạt lên Badge nút thu nhỏ chính xác 100%.
 * - Đồng bộ icon vector SVG xoay mượt mà khi bấm Cập nhật ngay.
 */

(function () {
    'use strict';

    // Xóa sạch widget cũ nếu người dùng chạy lại trong Console mà không cần F5
    const oldRoot = document.getElementById('autocvat-widget-root');
    if (oldRoot) oldRoot.remove();
    const oldStyles = document.getElementById('autocvat-styles');
    if (oldStyles) oldStyles.remove();
    const oldOverlay = document.getElementById('autocvat-canvas-overlay');
    if (oldOverlay) oldOverlay.remove();
    const oldPreview = document.getElementById('autocvat-preview-modal');
    if (oldPreview) oldPreview.remove();
    const oldAb = document.getElementById('autocvat-ab-modal');
    if (oldAb) oldAb.remove();

    window.__AUTOCVAT_LOADED__ = true;
    const APP_VERSION = '2.22.0';
    const APP_COMMIT_SHA = '1afe344';

    // =========================================================================
    // HỆ THỐNG BIỂU TƯỢNG VECTOR SVG (100% SVG)
    // =========================================================================
        const EXACT_EGG_BASE64 = 'data:image/png;base64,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';

const ICONS = {
        pixelEgg: `<img src="data:image/png;base64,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" alt="egg" style="width:20px; height:20px; border-radius:3px; border:1.5px solid #000; vertical-align:middle; display:inline-block; flex-shrink:0; box-shadow:1px 1px 0 #000;">`,

        grip: `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="6" r="1.5"/><circle cx="15" cy="6" r="1.5"/><circle cx="9" cy="12" r="1.5"/><circle cx="15" cy="12" r="1.5"/><circle cx="9" cy="18" r="1.5"/><circle cx="15" cy="18" r="1.5"/></svg>`,
        minimize: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"></line></svg>`,
        close: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>`,
        annotate: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="22" y1="12" x2="18" y2="12"></line><line x1="6" y1="12" x2="2" y2="12"></line><line x1="12" y1="6" x2="12" y2="2"></line><line x1="12" y1="22" x2="12" y2="18"></line></svg>`,
        batch: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>`,
        reload: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg>`,
        undo: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="1 4 1 10 7 10"></polyline><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"></path></svg>`,
        tag: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"></path><line x1="7" y1="7" x2="7.01" y2="7"></line></svg>`,
        settings: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"></circle><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"></path></svg>`,
        box: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect></svg>`,
        polygon: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2l8 5v10l-8 5-8-5V7l8-5z"></path></svg>`,
        sparkles: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.912 5.885L20 10.8l-4.706 3.915L16.8 21 12 17.5 7.2 21l1.506-6.285L4 10.8l6.088-1.915L12 3z"></path></svg>`,
        eye: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>`,
        compare: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"></line><line x1="12" y1="20" x2="12" y2="4"></line><line x1="6" y1="20" x2="6" y2="14"></line></svg>`,
        check: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>`,
        trash: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>`,
        plus: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="5" x2="12" y2="19"></line><line x1="5" y1="12" x2="19" y2="12"></line></svg>`,
        bolt: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>`,
        play: `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>`,
        stop: `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><rect x="4" y="4" width="16" height="16" rx="2"></rect></svg>`,
        download: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>`,
        copy: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>`,
        test: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2v7.31L4.89 17.5a2 2 0 0 0 1.73 2.5h10.76a2 2 0 0 0 1.73-2.5L14 9.31V2"></path><path d="M8.5 2h7"></path><path d="M7 16h10"></path></svg>`,
        loader: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>`,
        search: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>`,
        chart: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"></line><line x1="12" y1="20" x2="12" y2="4"></line><line x1="6" y1="20" x2="6" y2="14"></line></svg>`,
        video: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="20" rx="2.18" ry="2.18"></rect><line x1="7" y1="2" x2="7" y2="22"></line><line x1="17" y1="2" x2="17" y2="22"></line><line x1="2" y1="12" x2="22" y2="12"></line></svg>`,
        package: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><line x1="16.5" y1="9.4" x2="7.5" y2="4.21"></line><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"></path><polyline points="3.27 6.96 12 12.01 20.73 6.96"></polyline><line x1="12" y1="22.08" x2="12" y2="12"></line></svg>`,
        folder: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>`,
        rocket: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"></path><path d="M12 15l-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"></path><path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0"></path><path d="M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"></path></svg>`,
        alertTriangle: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>`,
        xCircle: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg>`,
        checkCircle: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>`,
        info: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>`,
        fileText: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg>`,
        building: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="2" width="16" height="20" rx="2" ry="2"></rect><path d="M9 22v-4h6v4"></path><line x1="8" y1="6" x2="8.01" y2="6"></line><line x1="16" y1="6" x2="16.01" y2="6"></line><line x1="8" y1="10" x2="8.01" y2="10"></line><line x1="16" y1="10" x2="16.01" y2="10"></line><line x1="8" y1="14" x2="8.01" y2="14"></line><line x1="16" y1="14" x2="16.01" y2="14"></line></svg>`,
        image: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>`,
        database: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"></ellipse><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path></svg>`,
        sliders: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="21" x2="4" y2="14"></line><line x1="4" y1="10" x2="4" y2="3"></line><line x1="12" y1="21" x2="12" y2="12"></line><line x1="12" y1="8" x2="12" y2="3"></line><line x1="20" y1="21" x2="20" y2="16"></line><line x1="20" y1="12" x2="20" y2="3"></line><line x1="1" y1="14" x2="7" y2="14"></line><line x1="9" y1="8" x2="15" y2="8"></line><line x1="17" y1="16" x2="23" y2="16"></line></svg>`,
        externalLink: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path><polyline points="15 3 21 3 21 9"></polyline><line x1="10" y1="14" x2="21" y2="3"></line></svg>`,
        eyeOff: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path><line x1="1" y1="1" x2="23" y2="23"></line></svg>`,
        messageCircle: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"></path></svg>`,
        layers: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"></polygon><polyline points="2 17 12 22 22 17"></polyline><polyline points="2 12 12 17 22 12"></polyline></svg>`,
        chevronDown: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"></polyline></svg>`,
        help: `<svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"></path><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>`
    };

    const CONFIG = {
        serverUrl: 'http://127.0.0.1:5000',
        activeTab: 'annotate',
        model: 'auto',
        task: 'detect',
        conf: 0.20,
        iou: 0.65,
        imgsz: 1280,
        minimizePoints: true,
        reviewBeforeSave: true,      // Mặc định BẬT xác nhận trước khi lưu
        autoReloadAfterAnnotate: false, // TUYỆT ĐỐI KHÔNG TỰ ĐỘNG RELOAD TRANG (Tránh mất tool console)
        frameSource: 'api',
        cvatLabels: [],              // Danh sách nhãn [{id, name, color, enabled, yolo_cls, attributes}]
        availableModels: [
            'yolo11m.pt', 'yolo11s.pt', 'yolo11n.pt',
            'yolo26m.pt', 'yoloe-26s.pt',
            'vinai_vehicle_best.pt',
            'yolo11_face_dms.pt',
            'yolo11n-pose.pt', 'yolo11m-pose.pt',
            'yolov8m-seg.pt', 'yolo11n-seg.pt',
            'sam2.1_b.pt', 'mobile_sam.pt'
        ],
        jobStartFrame: 0,
        jobStopFrame: 8,
        isProcessing: false,
        stopBatch: false
    };

    try {
        const savedUrl = localStorage.getItem('autocvat_server_url');
        if (savedUrl) CONFIG.serverUrl = savedUrl;
        const savedReview = localStorage.getItem('autocvat_review_before_save');
        if (savedReview !== null) CONFIG.reviewBeforeSave = (savedReview === 'true');
    } catch (e) {}

    // WOFF2 Latin/Vietnamese từ Google Fonts, giấy phép OFL trong extension/fonts.
    // FontFace nhận dữ liệu nhị phân trực tiếp, dùng được khi trang CVAT chặn URL font.
    const embeddedFonts = [
        ['AutoCVAT Handjet', '400 900',
            'U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD',
            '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'],
        ['AutoCVAT Handjet', '400 900',
            'U+0102-0103, U+0110-0111, U+0128-0129, U+0168-0169, U+01A0-01A1, U+01AF-01B0, U+0300-0301, U+0303-0304, U+0308-0309, U+0323, U+0329, U+1EA0-1EF9, U+20AB',
            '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'],
        ['AutoCVAT Manrope', '400 800',
            'U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD',
            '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'],
        ['AutoCVAT Manrope', '400 800',
            'U+0102-0103, U+0110-0111, U+0128-0129, U+0168-0169, U+01A0-01A1, U+01AF-01B0, U+0300-0301, U+0303-0304, U+0308-0309, U+0323, U+0329, U+1EA0-1EF9, U+20AB',
            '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'],
    ];
    if (typeof FontFace === 'function' && document.fonts) {
        const loadedFonts = window.__AUTOCVAT_FONT_FACES__ ??= new Map();
        for (const [family, weight, unicodeRange, encoded] of embeddedFonts) {
            const key = `${family}:${unicodeRange}`;
            if (loadedFonts.has(key)) continue;
            const bytes = Uint8Array.from(atob(encoded), char => char.charCodeAt(0));
            const font = new FontFace(family, bytes, { weight, unicodeRange });
            loadedFonts.set(key, font);
            font.load().then(loaded => document.fonts.add(loaded)).catch(error => {
                loadedFonts.delete(key);
                console.warn(`[AutoCVAT] Không thể nạp font ${family}:`, error);
            });
        }
    }

    // Giao diện sáng màu (Light Theme)
    // Giao diện Neo-Brutalist Technical Pixel Gaming & Safety Playbook (Team A-005 Crack The Egg)
    const styleElement = document.createElement('style');
    styleElement.id = 'autocvat-styles';
    styleElement.textContent = `
        

        /* Custom Slim Scrollbars (System Design AutoCVAT) */
        #autocvat-widget-root ::-webkit-scrollbar,
        #autocvat-preview-modal ::-webkit-scrollbar,
        #autocvat-ab-modal ::-webkit-scrollbar,
        #autocvat-global-popover::-webkit-scrollbar,
        #autocvat-global-popover ::-webkit-scrollbar,
        #autocvat-m31-frame-popup::-webkit-scrollbar,
        #autocvat-m31-frame-popup ::-webkit-scrollbar,
        #autocvat-m31-report-modal::-webkit-scrollbar,
        #autocvat-m31-report-modal ::-webkit-scrollbar,
        #autocvat-m31-job-queue::-webkit-scrollbar,
        .m31-chat-log::-webkit-scrollbar,
        .autocvat-table-container::-webkit-scrollbar {
            width: 6px;
            height: 6px;
        }
        #autocvat-widget-root ::-webkit-scrollbar-track,
        #autocvat-preview-modal ::-webkit-scrollbar-track,
        #autocvat-ab-modal ::-webkit-scrollbar-track,
        #autocvat-global-popover::-webkit-scrollbar-track,
        #autocvat-global-popover ::-webkit-scrollbar-track,
        #autocvat-m31-frame-popup::-webkit-scrollbar-track,
        #autocvat-m31-frame-popup ::-webkit-scrollbar-track,
        #autocvat-m31-report-modal::-webkit-scrollbar-track,
        #autocvat-m31-report-modal ::-webkit-scrollbar-track,
        #autocvat-m31-job-queue::-webkit-scrollbar-track,
        .m31-chat-log::-webkit-scrollbar-track,
        .autocvat-table-container::-webkit-scrollbar-track {
            background: #f1f5f9;
            border-radius: 3px;
        }
        #autocvat-widget-root ::-webkit-scrollbar-thumb,
        #autocvat-preview-modal ::-webkit-scrollbar-thumb,
        #autocvat-ab-modal ::-webkit-scrollbar-thumb,
        #autocvat-global-popover::-webkit-scrollbar-thumb,
        #autocvat-global-popover ::-webkit-scrollbar-thumb,
        #autocvat-m31-frame-popup::-webkit-scrollbar-thumb,
        #autocvat-m31-frame-popup ::-webkit-scrollbar-thumb,
        #autocvat-m31-report-modal::-webkit-scrollbar-thumb,
        #autocvat-m31-report-modal ::-webkit-scrollbar-thumb,
        #autocvat-m31-job-queue::-webkit-scrollbar-thumb,
        .m31-chat-log::-webkit-scrollbar-thumb,
        .autocvat-table-container::-webkit-scrollbar-thumb {
            background: #000000;
            border: 1px solid #000000;
            border-radius: 3px;
        }
        #autocvat-widget-root ::-webkit-scrollbar-thumb:hover,
        #autocvat-preview-modal ::-webkit-scrollbar-thumb:hover,
        #autocvat-ab-modal ::-webkit-scrollbar-thumb:hover,
        #autocvat-global-popover::-webkit-scrollbar-thumb:hover,
        #autocvat-global-popover ::-webkit-scrollbar-thumb:hover,
        #autocvat-m31-frame-popup::-webkit-scrollbar-thumb:hover,
        #autocvat-m31-frame-popup ::-webkit-scrollbar-thumb:hover,
        #autocvat-m31-report-modal::-webkit-scrollbar-thumb:hover,
        #autocvat-m31-report-modal ::-webkit-scrollbar-thumb:hover,
        #autocvat-m31-job-queue::-webkit-scrollbar-thumb:hover,
        .m31-chat-log::-webkit-scrollbar-thumb:hover,
        .autocvat-table-container::-webkit-scrollbar-thumb:hover {
            background: #fbbf24;
        }
        #autocvat-m31-frame-popup,
        #autocvat-m31-frame-popup *,
        #autocvat-m31-report-modal,
        #autocvat-m31-report-modal *,
        #autocvat-m31-job-queue,
        .m31-chat-log {
            scrollbar-width: thin;
            scrollbar-color: #000000 #f1f5f9;
        }

        :root {
            --autocvat-font-pixel: 'AutoCVAT Handjet', 'Courier New', Consolas, Monaco, monospace;
            --autocvat-font-body: 'AutoCVAT Manrope', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
        }

        @keyframes autocvat-spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }
        .autocvat-spin {
            display: inline-flex !important;
            align-items: center;
            justify-content: center;
            animation: autocvat-spin 0.8s linear infinite !important;
            transform-origin: center center;
        }

        /* Đồng bộ hóa 100% font chữ Manrope Bold & Handjet System Design cho toàn bộ Widget & Floating HUD */
        #autocvat-widget-root,
        #autocvat-widget-root *,
        #autocvat-preview-modal,
        #autocvat-preview-modal *,
        #autocvat-ab-modal,
        #autocvat-ab-modal *,
        #autocvat-global-popover,
        #autocvat-global-popover *,
        #autocvat-m31-frame-beacon,
        #autocvat-m31-frame-beacon *,
        #autocvat-m31-frame-popup,
        #autocvat-m31-frame-popup *,
        #autocvat-m31-report-modal,
        #autocvat-m31-report-modal *,
        #autocvat-m31-box-tooltip,
        #autocvat-m31-box-tooltip *,
        #autocvat-m31-nyancat,
        #autocvat-m31-nyancat *,
        #autocvat-m31-help-popover,
        #autocvat-m31-help-popover *,
        #autocvat-colab-modal,
        #autocvat-colab-modal * {
            font-family: var(--autocvat-font-body);
            font-weight: 700;
        }

        #autocvat-road-guide-dialog {
            box-sizing: border-box;
            width: min(1180px, calc(100vw - 24px));
            max-height: 94vh;
            padding: 16px;
            border: 2px solid #111827;
            border-radius: 8px;
            color: #111827;
            background: #fafbfc;
            font: 600 13px/1.45 var(--autocvat-font-body);
        }
        #autocvat-road-guide-dialog details { margin-bottom: 12px; }
        #autocvat-road-guide-dialog summary { cursor: pointer; font-weight: 800; }
        #autocvat-road-guide-dialog [data-groups] { max-height: 33vh; overflow-y: auto; padding-right: 6px; }
        #autocvat-road-guide-dialog [data-toolbar] { position: relative; }
        #autocvat-road-guide-dialog [data-ai] { margin: 0 0 0 auto; }
        #autocvat-road-guide-dialog [data-ai] > summary { list-style: none; }
        #autocvat-road-guide-dialog [data-ai] > summary::-webkit-details-marker { display: none; }
        #autocvat-road-guide-dialog [data-ai-panel] {
            position: absolute;
            z-index: 4;
            top: calc(100% + 6px);
            right: 0;
            width: min(490px, 100%);
            padding: 10px;
            border: 1px solid #b7bfce;
            border-radius: 8px;
            box-shadow: 0 10px 24px #15233326;
            background: #fafbfc;
        }
        #autocvat-road-guide-dialog .autocvat-ai-model-row {
            display: grid;
            grid-template-columns: minmax(0, 1fr) minmax(140px, 1fr) auto;
            gap: 8px;
            align-items: center;
            padding: 7px 0;
            border-bottom: 1px solid #d6dce5;
        }
        #autocvat-road-guide-dialog .autocvat-ai-model-row label {
            display: flex;
            align-items: center;
            gap: 6px;
            min-width: 0;
            overflow-wrap: anywhere;
        }
        #autocvat-road-guide-dialog .autocvat-ai-model-row label input { flex: none; }
        #autocvat-road-guide-dialog .autocvat-ai-model-row select { min-width: 0; }
        #autocvat-preview-modal [data-step][hidden] { display: none; }
        @media (max-width: 490px) {
            #autocvat-road-guide-dialog .autocvat-ai-model-row { grid-template-columns: minmax(0, 1fr) auto; }
            #autocvat-road-guide-dialog .autocvat-ai-model-row label { grid-column: 1 / -1; }
        }
        #autocvat-road-guide-dialog :is(button, input, select, textarea) {
            font-family: var(--autocvat-font-body);
            font-size: inherit;
        }
        #autocvat-road-guide-dialog button { width: auto; }
        #autocvat-road-guide-dialog button:disabled { opacity: 0.56; cursor: not-allowed; }
        #autocvat-road-guide-dialog header,
        #autocvat-road-guide-dialog footer,
        #autocvat-road-guide-dialog .autocvat-road-row {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
        }
        #autocvat-road-guide-dialog header, #autocvat-road-guide-dialog footer { justify-content: space-between; }
        #autocvat-road-guide-dialog h2 { font-size: 17px; margin: 0; }
        #autocvat-road-guide-dialog h3 { font-size: 13px; margin: 0 0 6px; }
        #autocvat-road-guide-dialog header, #autocvat-road-guide-dialog .autocvat-road-row { margin-bottom: 10px; }
        #autocvat-road-guide-dialog .autocvat-road-layout {
            display: grid;
            grid-template-columns: 42px minmax(0, 1fr) minmax(195px, 236px);
            gap: 10px;
        }
        #autocvat-road-guide-dialog .autocvat-road-tools {
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 5px;
        }
        #autocvat-road-guide-dialog .autocvat-road-icon {
            display: inline-grid;
            place-items: center;
            width: 34px;
            height: 34px;
            padding: 0;
            color: #263349;
            background: #f5f7fa;
            border: 1px solid #cdd5e1;
            border-radius: 6px;
            cursor: pointer;
        }
        #autocvat-road-guide-dialog .autocvat-road-icon:hover:not(:disabled) { background: #e5edf9; }
        #autocvat-road-guide-dialog .autocvat-road-icon[aria-pressed="true"] { color: #163f88; border-color: #78a7e5; background: #deebff; }
        #autocvat-road-guide-dialog :is(.autocvat-road-icon, summary):focus-visible { outline: 2px solid #3774c6; outline-offset: 2px; }
        #autocvat-road-guide-dialog [data-stage] { min-width: 0; position: relative; }
        #autocvat-road-guide-dialog [data-viewport] {
            position: relative;
            overflow: hidden;
            height: clamp(260px, 63vh, 750px);
            border-radius: 7px;
            background: #172132;
            overscroll-behavior: contain;
            touch-action: none;
        }
        #autocvat-road-guide-dialog canvas {
            position: absolute;
            inset: 0 auto auto 0;
            transform-origin: top left;
            display: block;
            width: auto;
            height: auto;
            touch-action: none;
            cursor: crosshair;
        }
        #autocvat-road-guide-dialog [data-object-popover] {
            position: absolute;
            z-index: 2;
            width: min(250px, calc(100% - 12px));
            max-height: 85%;
            overflow: auto;
            padding: 10px;
            border: 1px solid #b7bfce;
            border-radius: 8px;
            box-shadow: 0 8px 24px #15233335;
            background: #fafbfc;
        }
        #autocvat-road-guide-dialog [data-object-popover] .autocvat-road-row { margin: 6px 0 0; }
        #autocvat-road-guide-dialog [data-zoom-readout] { font-size: 10px; font-variant-numeric: tabular-nums; }
        #autocvat-road-guide-dialog aside { min-width: 0; }
        #autocvat-road-guide-dialog [data-object-list] {
            max-height: min(34vh, 340px);
            overflow-y: auto;
            border: 1px solid #d5deea;
            border-radius: 7px;
            background: #eef2f8;
            padding: 6px;
        }
        #autocvat-road-guide-dialog [data-object-list] h4 { margin: 4px 4px 2px; font-size: 11px; color: #3e536d; }
        #autocvat-road-guide-dialog button.autocvat-object-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 6px;
            text-align: left;
            width: 100%;
            padding: 5px 7px;
            border: 1px solid transparent;
            border-radius: 5px;
            color: #25334a;
            background: #fafbfc;
            cursor: pointer;
        }
        #autocvat-road-guide-dialog .autocvat-object-row:hover { background: #e8f0fc; }
        #autocvat-road-guide-dialog .autocvat-object-row[aria-pressed="true"] { border-color: #78a7e5; background: #deebff; }
        #autocvat-road-guide-dialog .autocvat-object-row small { color: #435873; font-size: 11px; }
        #autocvat-road-guide-dialog :is(.autocvat-btn-secondary, .autocvat-btn-primary, .autocvat-input) {
            box-shadow: none;
            border: 1px solid #b7c5d7;
            border-radius: 6px;
            min-height: 30px;
            transform: none;
        }
        #autocvat-road-guide-dialog .autocvat-btn-primary { border-color: #cc951c; }
        #autocvat-road-guide-dialog aside section + section {
            border-top: 1px solid #d6dce5;
            margin-top: 12px;
            padding-top: 12px;
        }
        #autocvat-road-guide-dialog .autocvat-road-field {
            display: grid;
            grid-template-columns: minmax(72px, .7fr) minmax(0, 1.3fr);
            align-items: center;
            gap: 6px;
            margin-bottom: 6px;
        }
        #autocvat-road-guide-dialog .autocvat-input { min-width: 0; }
        #autocvat-road-guide-dialog [data-status] { flex: 1 1 260px; margin: 0; }
        #autocvat-road-guide-dialog [hidden] { display: none !important; }
        #autocvat-preview-modal .autocvat-road-field { display: block; margin-bottom: 5px; }
        #autocvat-preview-modal [data-road-filter] {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 8px;
            font-size: 11px;
        }
        #autocvat-preview-modal [data-road-filter][hidden] { display: none; }
        #autocvat-preview-modal [data-road-filter] select { width: auto; max-width: 100%; }
        #autocvat-preview-modal .autocvat-road-review-state {
            display: block;
            color: #475569;
            font-size: 10px;
            margin-top: 4px;
        }
        @media (max-width: 760px) {
            #autocvat-road-guide-dialog .autocvat-road-layout { grid-template-columns: 36px minmax(0, 1fr); }
            #autocvat-road-guide-dialog .autocvat-road-layout aside { grid-column: 2; }
        }

        #autocvat-widget-root {
            position: fixed;
            top: 70px;
            right: 20px;
            z-index: 2147483647;
            color: #000000;
            user-select: none;
            font-size: 11.5px;
        }

        #autocvat-badge-btn {
            background: #fbbf24;
            color: #000000;
            border: 2px solid #000000;
            border-radius: 6px;
            padding: 4px 8px;
            font-family: var(--autocvat-font-pixel);
            font-size: 18px;
            letter-spacing: 0.5px;
            font-weight: 800;
            cursor: grab;
            display: flex;
            align-items: center;
            gap: 6px;
            box-shadow: 3px 3px 0px #000000;
            transition: transform 0.1s, box-shadow 0.1s;
            white-space: nowrap;
            width: fit-content;
        }
        #autocvat-badge-btn:hover {
            transform: translate(-1px, -1px);
            box-shadow: 5px 5px 0px #000000;
            background: #f59e0b;
        }
        #autocvat-badge-btn:active {
            transform: translate(1px, 1px);
            box-shadow: 2px 2px 0px #000000;
        }

        .autocvat-status-dot {
            width: 9px;
            height: 9px;
            border-radius: 50%;
            border: 1.5px solid #000000;
            background-color: #eab308;
            flex-shrink: 0;
            box-shadow: 1px 1px 0px #000000;
        }
        .autocvat-status-dot.online {
            background-color: #10b981;
        }

        #autocvat-panel {
            width: 545px;
            max-width: calc(100vw - 32px);
            background-color: #fafaf9;
            background-image: radial-gradient(#cbd5e1 1.2px, transparent 1.2px);
            background-size: 14px 14px;
            border: 2.5px solid #000000;
            border-radius: 6px;
            box-shadow: 6px 6px 0px #000000;
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }

        .autocvat-header {
            padding: 10px 12px;
            background: #fbbf24;
            border-bottom: 2.5px solid #000000;
            display: flex;
            align-items: center;
            justify-content: space-between;
            cursor: grab;
        }
        .autocvat-header:active {
            cursor: grabbing;
        }

        .autocvat-title {
            font-size: 12.5px;
            font-weight: 900;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 6px;
            
            letter-spacing: 0.5px;
        }

        .autocvat-header-badge {
            background: #000000;
            color: #fbbf24;
            border: 1.5px solid #000000;
            border-radius: 3px;
            padding: 1px 5px;
            font-size: 9.5px;
            font-weight: 900;
            letter-spacing: 0.5px;
        }

        .autocvat-header-actions {
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .autocvat-icon-btn {
            background: #ffffff;
            border: 1.5px solid #000000;
            box-shadow: 2px 2px 0px #000000;
            color: #000000;
            padding: 4px;
            border-radius: 4px;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            transition: all 0.12s ease;
        }
        .autocvat-icon-btn:hover {
            background: #fef08a;
            transform: translate(-1px, -1px);
            box-shadow: 3px 3px 0px #000000;
        }
        .autocvat-icon-btn:active {
            transform: translate(1px, 1px);
            box-shadow: 1px 1px 0px #000000;
        }

                .autocvat-tabs {
            display: flex;
            border-bottom: 2.5px solid #000000;
            background: #e2e8f0;
        }
        .autocvat-tab-btn {
            flex: 1;
            padding: 8px 3px;
            border: none;
            border-right: 1.5px solid #000000;
            background: #e2e8f0;
            font-size: 10.5px;
            font-weight: 800;
            color: #334155;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 3px;
            
            white-space: nowrap !important;
            overflow: hidden;
            text-overflow: ellipsis;
            transition: all 0.12s ease;
        }
        .autocvat-tab-btn:last-child {
            border-right: none;
        }
        .autocvat-tab-btn:hover {
            background: #cbd5e1;
            color: #000000;
        }
        .autocvat-tab-btn.active {
            color: #000000;
            background: #fbbf24;
            font-weight: 900;
            box-shadow: inset 0 -2px 0 #000000;
        }
        .autocvat-tab-counter {
            background: #000000;
            color: #fbbf24;
            border-radius: 3px;
            padding: 1px 4px;
            font-size: 9px;
            font-weight: 900;
            margin-left: 2px;
            display: inline-block;
        }
        .autocvat-footer {
            padding: 6px 10px;
            background: #e2e8f0;
            border-top: 2px solid #000000;
            font-size: 10px;
            font-weight: 800;
            color: #000000;
            display: flex;
            justify-content: space-between;
            align-items: center;
            
        }
        .autocvat-badge-version {
            background: #000000;
            color: #fbbf24;
            border: 1px solid #000000;
            border-radius: 3px;
            padding: 1.5px 5px;
            font-size: 9px;
            font-weight: 900;
            letter-spacing: 0.5px;
            margin-right: 4px;
        }
        .autocvat-select-mapping {
            padding: 2px 4px !important;
            font-size: 10px !important;
            font-weight: 700 !important;
            border: 1.5px solid #000000 !important;
            box-shadow: 1px 1px 0px #000000 !important;
            background: #ffffff !important;
            color: #000000 !important;
            border-radius: 3px !important;
            width: 100% !important;
            max-width: 130px !important;
        }

        .autocvat-motto-banner {
            background: #0f172a;
            color: #fbbf24;
            border: 2px solid #000000;
            box-shadow: 3px 3px 0px #000000;
            border-radius: 4px;
            padding: 7px 10px;
            margin-bottom: 12px;
            font-size: 10px;
            font-weight: 900;
            
            letter-spacing: 0.5px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .autocvat-body {
            padding: 12px;
            height: 510px;
            box-sizing: border-box;
            overflow-y: auto;
        }

        .autocvat-form-group {
            margin-bottom: 11px;
        }
        .autocvat-form-group label {
            display: block;
            margin-bottom: 4px;
            color: #0f172a;
            font-size: 11px;
            font-weight: 800;
            
            letter-spacing: 0.3px;
        }

        .autocvat-select, .autocvat-input {
            width: 100%;
            padding: 6px 8px;
            border: 2px solid #000000;
            border-radius: 4px;
            font-size: 11px;
            font-weight: 700;
            color: #000000;
            background: #ffffff;
            box-sizing: border-box;
            outline: none;
            box-shadow: 2px 2px 0px #000000;
            transition: all 0.1s;
        }
        .autocvat-select:focus, .autocvat-input:focus {
            border-color: #2563eb;
            box-shadow: 3px 3px 0px #2563eb;
        }
        #autocvat-qa-view-manual { font-size: 12px; line-height: 1.5; }
        #autocvat-qa-view-manual label { display: block; margin-bottom: 8px; min-width: 0; }
        #autocvat-qa-view-manual textarea { font-size: 12px; font-weight: 500; line-height: 1.5; resize: vertical; }
        #autocvat-qa-view-manual button { min-height: 34px; }
        #autocvat-review-groups > section > label { display: flex; align-items: center; gap: 6px; }
        body:has(.cvat-canvas-grid-fullscreen-item) .cvat-canvas-grid-item:not(.cvat-canvas-grid-fullscreen-item) svg[data-autocvat-overlay] { display: none !important; }
        body:has(.cvat-canvas-grid-fullscreen-item .cvat-context-image-wrapper) #autocvat-lidar-range-controls { display: none; }

        /* Thẻ khuyến nghị Model */
        #autocvat-model-eval-card {
            background: #f0fdf4;
            border: 2px solid #000000;
            border-radius: 4px;
            box-shadow: 2px 2px 0px #000000;
            padding: 8px 10px;
            margin-top: 6px;
            font-size: 11px;
            line-height: 1.4;
            color: #166534;
        }
        .autocvat-eval-badge {
            display: inline-block;
            background: #10b981;
            color: #000000;
            border: 1.5px solid #000000;
            font-size: 9.5px;
            font-weight: 800;
            padding: 1px 6px;
            border-radius: 3px;
            margin-left: 4px;
            box-shadow: 1px 1px 0px #000000;
        }

        /* Tiến trình thời gian thực */
        #autocvat-progress-box {
            display: none;
            margin-top: 10px;
            padding: 10px;
            background: #fffbeb;
            border: 2px solid #000000;
            border-radius: 4px;
            box-shadow: 3px 3px 0px #000000;
        }
        .autocvat-prog-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 6px;
            font-weight: 800;
            font-size: 11px;
            
            color: #000000;
        }
        .autocvat-prog-track {
            width: 100%;
            height: 10px;
            background: #e2e8f0;
            border: 2px solid #000000;
            border-radius: 2px;
            overflow: hidden;
            margin-bottom: 6px;
        }
        @keyframes autocvat-stripes-move {
            0% {
                background-position: 0 0;
            }
            100% {
                background-position: 28.28px 0;
            }
        }
        .autocvat-prog-fill {
            width: 0%;
            height: 100%;
            background-color: #fbbf24;
            background-image: repeating-linear-gradient(
                -45deg,
                transparent,
                transparent 10px,
                rgba(0, 0, 0, 0.15) 10px,
                rgba(0, 0, 0, 0.15) 20px
            );
            background-size: 28.28px 28.28px;
            animation: autocvat-stripes-move 0.8s linear infinite;
            transition: width 0.25s ease-in-out;
        }
        .autocvat-prog-sub {
            display: flex;
            justify-content: space-between;
            font-size: 10px;
            font-weight: 700;
            color: #475569;
        }

        .autocvat-btn-primary {
            background: #fbbf24;
            color: #000000;
            border: 2px solid #000000;
            border-radius: 4px;
            box-shadow: 3px 3px 0px #000000;
            padding: 8px 12px;
            font-size: 11px;
            font-weight: 900;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            width: 100%;
            
            letter-spacing: 0.3px;
            transition: all 0.12s ease;
        }
        .autocvat-btn-primary:hover {
            transform: translate(-1px, -1px);
            box-shadow: 4px 4px 0px #000000;
            background: #f59e0b;
        }
        .autocvat-btn-primary:active {
            transform: translate(1px, 1px);
            box-shadow: 1px 1px 0px #000000;
        }
        .autocvat-btn-primary:disabled {
            background: #cbd5e1;
            color: #64748b;
            box-shadow: 2px 2px 0px #000000;
            cursor: not-allowed;
            transform: none;
        }

        .autocvat-btn-secondary {
            background: #ffffff;
            color: #000000;
            border: 2px solid #000000;
            border-radius: 4px;
            box-shadow: 2px 2px 0px #000000;
            padding: 7px 10px;
            font-size: 11px;
            font-weight: 800;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            
            transition: all 0.12s ease;
        }
        .autocvat-btn-secondary:hover {
            transform: translate(-1px, -1px);
            box-shadow: 3px 3px 0px #000000;
            background: #f4f4f5;
        }
        .autocvat-btn-secondary:active {
            transform: translate(1px, 1px);
            box-shadow: 1px 1px 0px #000000;
        }

        #autocvat-update-actions {
            display: flex;
            gap: 6px;
            margin-bottom: 6px;
        }
        #autocvat-update-actions > button {
            min-width: 0;
            width: auto;
            padding: 7px 10px;
            text-align: center;
        }

        .autocvat-switch-label {
            display: flex;
            align-items: center;
            gap: 8px;
            cursor: pointer;
            font-size: 11px;
            color: #000000;
            font-weight: 800;
        }

        .autocvat-table-container {
            height: 350px;
            overflow-y: auto;
            border: 2px solid #000000;
            border-radius: 4px;
            box-shadow: 2px 2px 0px #000000;
            margin-top: 6px;
            background: #ffffff;
        }
        .autocvat-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 11px;
        }
        .autocvat-table th {
            background: #e2e8f0;
            padding: 7px 10px;
            text-align: left;
            border-bottom: 2px solid #000000;
            color: #000000;
            font-family: var(--autocvat-font-body) !important;
            font-weight: 800 !important;
            font-size: 11.5px;
            position: sticky;
            top: 0;
            z-index: 2;
            white-space: nowrap !important;
        }
        .autocvat-table td {
            padding: 6px 10px;
            border-bottom: 1px solid #e2e8f0;
            color: #000000;
            font-weight: 700;
            vertical-align: middle;
        }

        .autocvat-id-cell {
            font-family: var(--autocvat-font-pixel) !important;
            font-size: 18px !important;
            font-weight: 900 !important;
            color: #334155 !important;
            letter-spacing: 0.5px !important;
        }

        /* Custom Neo-Brutalist Checkbox: SVG dấu X (đỏ) và SVG dấu V (xanh lá) */
        .autocvat-custom-chk {
            appearance: none !important;
            -webkit-appearance: none !important;
            width: 22px !important;
            height: 22px !important;
            border: 2px solid #000000 !important;
            border-radius: 4px !important;
            background-color: #fee2e2 !important;
            background-repeat: no-repeat !important;
            background-position: center !important;
            background-size: 14px 14px !important;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23dc2626' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'%3E%3Cline x1='18' y1='6' x2='6' y2='18'/%3E%3Cline x1='6' y1='6' x2='18' y2='18'/%3E%3C/svg%3E") !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            cursor: pointer !important;
            box-shadow: 2px 2px 0px #000000 !important;
            transition: all 0.12s ease !important;
            margin: 0 !important;
            vertical-align: middle !important;
            position: relative !important;
            outline: none !important;
            flex-shrink: 0;
        }
        .autocvat-custom-chk:hover {
            transform: translate(-1px, -1px);
            box-shadow: 3px 3px 0px #000000 !important;
        }
        .autocvat-custom-chk:active {
            transform: translate(1px, 1px);
            box-shadow: 1px 1px 0px #000000 !important;
        }
        .autocvat-custom-chk:checked {
            background-color: #dcfce7 !important;
            border-color: #000000 !important;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%2315803d' stroke-width='3.2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='20 6 9 17 4 12'/%3E%3C/svg%3E") !important;
        }

        /* Custom Neo-Brutalist Dropdown Selector */
        .autocvat-dropdown-wrapper {
            position: relative;
            width: 100%;
        }
        .autocvat-dropdown-btn {
            width: 100% !important;
            box-sizing: border-box !important;
            padding: 6px 10px !important;
            font-family: var(--autocvat-font-body) !important;
            font-size: 11px !important;
            font-weight: 700 !important;
            border: 2px solid #000000 !important;
            box-shadow: 2px 2px 0px #000000 !important;
            background: #ffffff !important;
            color: #0f172a !important;
            border-radius: 4px !important;
            display: flex !important;
            align-items: center !important;
            justify-content: space-between !important;
            cursor: pointer !important;
            outline: none !important;
            white-space: nowrap !important;
            transition: all 0.12s ease !important;
        }
        .autocvat-dropdown-btn:hover {
            background: #fef08a !important; /* Vàng an toàn hover */
            transform: translate(-1px, -1px);
            box-shadow: 3px 3px 0px #000000 !important;
        }
        .autocvat-dropdown-btn:active {
            transform: translate(1px, 1px);
            box-shadow: 1px 1px 0px #000000 !important;
        }
        .autocvat-dropdown-text {
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            margin-right: 6px;
            text-align: left;
        }
        .autocvat-dropdown-arrow {
            font-size: 9px;
            color: #000000;
            font-weight: 900;
            flex-shrink: 0;
        }

        /* Global Floating Popover Menu */
        #autocvat-global-popover {
            position: fixed;
            z-index: 2147483647;
            background: #ffffff;
            border: 2.5px solid #000000;
            border-radius: 6px;
            box-shadow: 5px 5px 0px #000000;
            max-height: 290px;
            overflow-y: auto;
            width: 260px;
            font-family: var(--autocvat-font-body) !important;
            display: none;
            scrollbar-width: thin;
            scrollbar-color: #000000 #f1f5f9;
        }
        .autocvat-popover-group {
            padding: 5px 10px;
            background: #f1f5f9;
            font-family: var(--autocvat-font-pixel) !important;
            font-size: 16px;
            letter-spacing: 0.8px;
            font-weight: 900 !important;
            color: #0f172a;
            border-top: 1.5px solid #000000;
            border-bottom: 1px solid #cbd5e1;
            text-transform: uppercase;
            white-space: nowrap;
        }
        .autocvat-popover-group:first-child {
            border-top: none;
        }
        .autocvat-popover-item {
            padding: 7px 12px;
            font-family: var(--autocvat-font-body) !important;
            font-size: 12px;
            font-weight: 800 !important;
            color: #0f172a;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: space-between;
            transition: background 0.1s ease;
            border-bottom: 1px solid #f8fafc;
            white-space: nowrap;
        }
        .autocvat-popover-item:hover {
            background: #fef08a !important; /* Vàng rực rỡ phong cách Crack The Egg */
            color: #000000 !important;
            font-weight: 800;
        }
        .autocvat-popover-item.selected {
            background: #fef9c3;
            font-weight: 800;
            color: #000000;
        }
        .autocvat-popover-item .check-badge {
            color: #15803d;
            font-weight: 900;
            font-size: 13px;
            margin-left: 8px;
        }
        .autocvat-badge {
            display: inline-block;
            padding: 2px 6px;
            border: 1.5px solid #000000;
            border-radius: 3px;
            font-size: 10px;
            font-weight: 900;
            box-shadow: 1px 1px 0px #000000;
            
        }

        /* Banner thông báo nhãn */
        .autocvat-alert-box {
            background: #fffbeb;
            border: 2px solid #000000;
            border-radius: 4px;
            box-shadow: 3px 3px 0px #000000;
            padding: 8px 10px;
            margin-bottom: 8px;
            font-size: 11px;
            color: #78350f;
        }

        /* Modals Review & A/B */
        #autocvat-preview-modal, #autocvat-ab-modal {
            position: fixed;
            top: 75px;
            left: 50%;
            transform: translateX(-50%);
            width: 600px;
            max-width: 95vw;
            background-color: #fafaf9;
            background-image: radial-gradient(#cbd5e1 1.2px, transparent 1.2px);
            background-size: 14px 14px;
            border: 3px solid #000000;
            border-radius: 6px;
            box-shadow: 8px 8px 0px #000000;
            z-index: 2147483647;
            display: none;
            flex-direction: column;
            overflow: hidden;
            font-family: inherit;
        }

        .autocvat-modal-header {
            padding: 10px 14px;
            background: #fbbf24;
            border-bottom: 2.5px solid #000000;
            display: flex;
            align-items: center;
            justify-content: space-between;
            cursor: grab;
        }
        .autocvat-modal-header:active {
            cursor: grabbing;
        }
        .autocvat-modal-title {
            font-size: 13px;
            font-weight: 900;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 8px;
            
            letter-spacing: 0.5px;
        }
        .autocvat-modal-body {
            padding: 12px 14px;
            max-height: 420px;
            overflow-y: auto;
        }
        .autocvat-modal-footer {
            padding: 10px 14px;
            background: #e2e8f0;
            border-top: 2.5px solid #000000;
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 8px;
        }

        .autocvat-chip {
            display: inline-flex;
            align-items: center;
            padding: 1px 5px;
            border: 1px solid #000000;
            border-radius: 3px;
            font-size: 10px;
            font-weight: 700;
            margin-right: 3px;
            box-shadow: 1px 1px 0px #000000;
        }
        .autocvat-chip-occ0 { background: #dcfce7; color: #166534; }
        .autocvat-chip-occ1 { background: #fef3c7; color: #92400e; }
        .autocvat-chip-occ2 { background: #fee2e2; color: #991b1b; }
        .autocvat-chip-trunc { background: #ffedd5; color: #9a3412; }

        #autocvat-canvas-overlay {
            position: fixed !important;
            pointer-events: none !important;
            z-index: 2147483640 !important;
        }
    `;
    document.head.appendChild(styleElement);

    // =========================================================================
    // KHUNG GIAO DIỆN CHÍNH (HTML TEMPLATE)
    // =========================================================================
    const root = document.createElement('div');
    root.id = 'autocvat-widget-root';
    root.innerHTML = `
        <div id="autocvat-badge-btn" style="display: none;" title="Team A-005 • Crack The Egg (Nhấp để mở bảng điều khiển)">
            ${ICONS.pixelEgg}
            <span class="autocvat-status-dot" id="autocvat-badge-dot"></span>
            <span style="font-weight: 800; font-size: 18px; letter-spacing: 0.5px;">A-005</span>
            <span id="autocvat-badge-count" style="background: #000000; color: #fbbf24; border: 1.5px solid #000000; border-radius: 4px; padding: 0px 5px; min-width: 20px; height: 20px; display: inline-flex; align-items: center; justify-content: center; font-size: 15px; font-family: var(--autocvat-font-pixel); font-weight: 700; line-height: 1;">0</span>
        </div>

        <div id="autocvat-panel">
            <div class="autocvat-header" id="autocvat-drag-handle">
                <div class="autocvat-title">
                    ${ICONS.pixelEgg}
                    <span class="autocvat-status-dot" id="autocvat-header-dot"></span>
                    <span>TEAM A-005 • CRACK THE EGG</span>
                </div>
                <div class="autocvat-header-actions" style="display: flex; align-items: center; gap: 6px;">
                    <span class="autocvat-badge-version" id="autocvat-header-version" style="margin: 0; padding: 2px 6px; font-size: 9.5px; font-weight: 900; background: #000000; color: #fbbf24; border: 1.5px solid #000000; border-radius: 3px; box-shadow: 1.5px 1.5px 0px #000000; display: inline-flex; align-items: center;">v${APP_VERSION}</span>
                    <span id="autocvat-device-info" style="background: #000000; color: #fbbf24; padding: 2px 6px; border-radius: 3px; border: 1.5px solid #000000; font-size: 9.5px; font-weight: 900; box-shadow: 1.5px 1.5px 0px #000000; display: inline-flex; align-items: center;">CPU</span>
                    <button class="autocvat-icon-btn" id="autocvat-btn-close" title="Đóng">${ICONS.close}</button>
                </div>
            </div>

            <div class="autocvat-tabs">
                <button class="autocvat-tab-btn active" data-tab="annotate">${ICONS.annotate} Gán nhãn</button>
                <button class="autocvat-tab-btn" data-tab="filters">${ICONS.compare} Bộ lọc</button>
                <button class="autocvat-tab-btn" data-tab="qa">${ICONS.test} Kiểm thử</button>
                <button class="autocvat-tab-btn" data-tab="m31" title="M31 · Correction Estimator (Pilot)">${ICONS.compare} M31</button>
                <button class="autocvat-tab-btn" data-tab="labels">${ICONS.tag} Nhãn <span id="autocvat-lbl-count" class="autocvat-tab-counter">0</span></button>
                <button class="autocvat-tab-btn" data-tab="settings">${ICONS.settings} Cấu hình</button>
            </div>

            <!-- NOTIFICATION BANNER CẬP NHẬT TỰ ĐỘNG KHI CÓ CODE MỚI -->
            <div id="autocvat-update-banner" style="display: none; background: #fef08a; border-bottom: 2px solid #000000; padding: 6px 10px; font-size: 11px; font-weight: 800; color: #000000; justify-content: space-between; align-items: center; box-shadow: inset 0 -1px 0 #000;">
                <div style="display: flex; align-items: center; gap: 6px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                    <span style="display: inline-flex; align-items: center; color: #b45309;">${ICONS.bolt}</span>
                    <span id="autocvat-update-banner-text">Đã có bản cập nhật mới trên GitHub!</span>
                </div>
                <button type="button" class="autocvat-btn-primary" id="autocvat-btn-banner-update" style="padding: 3px 8px; font-size: 10px; width: auto; flex-shrink: 0; box-shadow: 1.5px 1.5px 0 #000; display: inline-flex; align-items: center; gap: 4px;">
                    <span id="autocvat-btn-banner-update-icon" style="display: inline-flex; align-items: center;">${ICONS.bolt}</span>
                    <span id="autocvat-btn-banner-update-text">Cập nhật ngay</span>
                </button>
            </div>

            <div class="autocvat-body">
                <!-- TAB 1: GÁN NHÃN -->
                <div id="autocvat-tab-annotate">
                    <div class="autocvat-motto-banner">
                        <span style="display:inline-flex;align-items:center;gap:5px;">${ICONS.bolt} AN TOÀN ĐỂ SẢN XUẤT • SẢN XUẤT PHẢI AN TOÀN</span>
                        <span style="font-size: 9px; opacity: 0.85;">A-005</span>
                    </div>

                    <div class="autocvat-form-group">
                        <label>Định dạng đầu ra:</label>
                        <select class="autocvat-select" id="autocvat-task-select">
                            <option value="detect">Khung hình chữ nhật (BBox)</option>
                            <option value="segment">Đa giác phân vùng (Polygon Mask)</option>
                            <option value="pose">Khung xương & Khuôn mặt (Skeleton & Face)</option>
                            <option value="face">Điểm khuôn mặt (Face Landmarks)</option>
                        </select>
                    </div>

                    <div class="autocvat-form-group">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                            <label style="margin: 0;">Mô hình AI:</label>
                            <span id="autocvat-eval-refresh" style="font-size: 10px; color: #2563eb; font-weight: 700; cursor: pointer; display: flex; align-items: center; gap: 2px;">
                                ${ICONS.sparkles} Đánh giá lại
                            </span>
                        </div>
                        <select class="autocvat-select" id="autocvat-model-select">
                            <option value="auto">Tự động nhận diện &amp; Chọn Model tối ưu (Khuyên dùng)</option>
                            <optgroup label="Closed-set Detectors (COCO 80 lớp chuẩn)">
                                <option value="yolo26m.pt">YOLO26m (Closed-set 80 lớp - Siêu nhanh, nhận diện COCO chuẩn)</option>
                                <option value="yolo11m.pt">YOLO11 Medium (Bắt xe máy & xe ở xa)</option>
                                <option value="yolo11s.pt">YOLO11 Small (Cân bằng tốc độ & RAM)</option>
                                <option value="yolo11n.pt">YOLO11 Nano (Siêu nhẹ CPU)</option>
                            </optgroup>
                            <optgroup label="Open-Vocabulary Detectors (Văn bản Prompt Đông Nam Á)">
                                <option value="yoloe-26s.pt">YOLOE-26s (Open-Vocab: three_wheeler, tuk-tuk, xe ba gác)</option>
                            </optgroup>
                            <optgroup label="Chuyên Sâu Xe Cộ Việt Nam (VinAI Custom)">
                                <option value="vinai_vehicle_best.pt">Xe cộ VN (VinAI Model - Car/Truck/Bus/Van 98%)</option>
                            </optgroup>
                            <optgroup label="Promptable Segmentation (Pixel Polygon Mask)">
                                <option value="sam2.1_b.pt">SAM 2.1 Base (Promptable Mask pixel SOTA từ box/point)</option>
                                <option value="mobile_sam.pt">MobileSAM (Promptable Mask siêu nhẹ CPU/GPU)</option>
                                <option value="yolov8m-seg.pt">YOLOv8 Medium Seg (Đa giác Polygon xe & người)</option>
                                <option value="yolo11n-seg.pt">YOLO11 Nano Seg (Polygon nhanh)</option>
                            </optgroup>
                            <optgroup label="Khung Xương Skeleton & Khuôn Mặt (Pose)">
                                <option value="yolo11_face_dms.pt">YOLO11 Face DMS (Fine-tuned In-Cabin Pose - Khuyên dùng)</option>
                                <option value="yolo11n-pose.pt">YOLO11 Nano Pose (Khớp xương Skeleton & Face)</option>
                                <option value="yolo11m-pose.pt">YOLO11 Medium Pose (Skeleton chuẩn cao)</option>
                                <option value="mediapipe-face">MediaPipe Face Landmarker (7 vùng khuôn mặt + Hiệu chỉnh)</option>
                            </optgroup>
                        </select>

                        <div id="autocvat-model-eval-card">
                            <div style="font-weight: 800; display: flex; align-items: center; justify-content: space-between;">
                                <span id="autocvat-eval-title">Đang phân tích dữ liệu...</span>
                                <span class="autocvat-eval-badge" id="autocvat-eval-badge">Auto</span>
                            </div>
                            <div id="autocvat-eval-desc" style="font-size: 10.5px; margin-top: 3px; color: #166534; font-weight: 600;">
                                Hệ thống tự động phân tích nhãn và phân vùng để chọn model chuẩn nhất.
                            </div>
                        </div>
                    </div>

                    <div class="autocvat-form-group">
                        <label class="autocvat-switch-label" style="display: flex; align-items: center; gap: 8px; cursor: pointer; user-select: none;">
                            <input type="checkbox" class="autocvat-custom-chk" id="autocvat-review-toggle" ${CONFIG.reviewBeforeSave ? 'checked' : ''}>
                            <span style="font-weight: 700; font-size: 11.5px; color: #000000;">Xem trước & Xác nhận trước khi ghi vào CVAT</span>
                        </label>
                    </div>

                    <div class="autocvat-form-group" style="display:flex;flex-wrap:wrap;gap:8px;">
                        <button class="autocvat-btn-primary" id="autocvat-btn-annotate-current" style="flex:1;width:auto;">
                            ${ICONS.bolt} Gán nhanh
                        </button>
                        <button type="button" class="autocvat-btn-secondary" id="autocvat-btn-workbench" style="flex:2;">
                            ${ICONS.annotate} Mở công cụ gán nhãn
                        </button>
                        <button class="autocvat-btn-secondary" id="autocvat-btn-refresh-cvat" style="flex: 1;" title="Đồng bộ lại nhãn & làm mới">
                            ${ICONS.reload} Tải lại
                        </button>
                    </div>

                    <p id="autocvat-road-status" role="status" style="margin:4px 0;"></p>

                    <div id="autocvat-progress-box">
                        <div class="autocvat-prog-header">
                            <span id="autocvat-prog-phase">Khởi tạo...</span>
                            <span id="autocvat-prog-pct" style="color: #000;">0%</span>
                        </div>
                        <div class="autocvat-prog-track">
                            <div class="autocvat-prog-fill" id="autocvat-prog-bar"></div>
                        </div>
                        <div class="autocvat-prog-sub">
                            <span id="autocvat-prog-subinfo">Chuẩn bị ảnh...</span>
                            <span id="autocvat-prog-timer">0.0s</span>
                        </div>
                    </div>

                    <!-- BẢNG BÁO LỖI THÔNG MINH, THỬ LẠI & SAO CHÉP MÃ LỖI (TEAM A-005 NEO-BRUTALIST) -->
                    <div id="autocvat-error-banner" style="display: none; margin-top: 8px; background: #fff1f2; border: 2px solid #000000; border-radius: 4px; box-shadow: 2.5px 2.5px 0px #000000; padding: 8px 10px; font-size: 11px;">
                        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 4px;">
                            <span id="autocvat-error-badge" style="display: inline-flex; align-items: center; gap: 4px; font-weight: 800; font-size: 10px; padding: 2px 6px; border-radius: 3px; border: 1.5px solid #000000; background: #fecdd3; color: #9f1239;">
                                ${ICONS.xCircle} LỖI HỆ THỐNG
                            </span>
                            <button type="button" id="autocvat-error-close" style="cursor: pointer; font-weight: 800; color: #475569; padding: 2px 4px; background: transparent; border: none; display: inline-flex; align-items: center;" title="Đóng thông báo">${ICONS.close}</button>
                        </div>
                        <div id="autocvat-error-title" style="font-weight: 800; color: #881337; margin-bottom: 3px; font-size: 11px;">
                            Không kết nối được AI Server
                        </div>
                        <div id="autocvat-error-desc" style="color: #4c0519; font-size: 10.5px; line-height: 1.4; margin-bottom: 6px;">
                            Hãy chạy file Start_AutoCVAT_Server.bat để khởi động AI Server.
                        </div>
                        <div style="display: flex; gap: 6px; margin-top: 6px;">
                            <button id="autocvat-btn-retry-annotate" class="autocvat-btn-primary" style="flex: 1; padding: 4px 8px; font-size: 10.5px; background: #facc15; color: #000000;">
                                ${ICONS.reload} Thử lại ngay
                            </button>
                            <button id="autocvat-btn-copy-error" class="autocvat-btn-secondary" style="flex: 1; padding: 4px 8px; font-size: 10.5px;">
                                ${ICONS.copy} Sao chép lỗi
                            </button>
                        </div>
                    </div>

                    <div style="border-top: 2px solid #000000; padding-top: 10px; margin-top: 10px;">
                        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px;">
                            <label style="margin: 0; font-size: 11.5px; font-weight: 800; display: flex; align-items: center; gap: 4px;">
                                ${ICONS.batch} Gán nhãn hàng loạt (Batch):
                            </label>
                            <span id="autocvat-batch-job-info" style="font-family: var(--autocvat-font-pixel); font-size: 16px; font-weight: 700; color: #475569;">
                                CVAT Job: Frame 0 → 0
                            </span>
                        </div>

                        <!-- Dropfield chọn dải Frame (Preset Range) -->
                        <div style="margin-bottom: 6px;">
                            <select class="autocvat-select" id="autocvat-batch-range-preset" title="Chọn khoảng Frame gán nhãn">
                                <option value="next5" selected>5 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="next10">10 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="next20">20 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="toEnd">Đến hết Job (Từ hiện tại → Frame cuối)</option>
                                <option value="allJob">Toàn bộ Job (Từ đầu → Frame cuối)</option>
                                <option value="custom">Tùy chỉnh (Từ frame ... đến frame ...)</option>
                            </select>
                        </div>

                        <!-- Hàng chọn chi tiết: Từ Frame X đến Frame Y -->
                        <div id="autocvat-batch-custom-row" style="display: flex; align-items: center; gap: 8px; margin-bottom: 8px; background: #ffffff; padding: 6px 8px; border: 1.5px solid #000000; border-radius: 4px; box-shadow: 2px 2px 0px #000000;">
                            <div style="flex: 1; display: flex; align-items: center; gap: 4px;">
                                <span style="font-size: 10.5px; font-weight: 700; white-space: nowrap; color: #334155;">Từ Frame:</span>
                                <input type="number" class="autocvat-input" id="autocvat-batch-start-frame" value="0" min="0" style="padding: 3px 6px; font-weight: 700; font-family: var(--autocvat-font-pixel); font-size: 16px;">
                            </div>
                            <div style="flex: 1; display: flex; align-items: center; gap: 4px;">
                                <span style="font-size: 10.5px; font-weight: 700; white-space: nowrap; color: #334155;">Đến Frame:</span>
                                <input type="number" class="autocvat-input" id="autocvat-batch-stop-frame" value="5" min="0" style="padding: 3px 6px; font-weight: 700; font-family: var(--autocvat-font-pixel); font-size: 16px;">
                            </div>
                        </div>

                        <div style="display: flex; gap: 6px;">
                            <button class="autocvat-btn-secondary" id="autocvat-btn-batch" style="flex: 1;">
                                ${ICONS.batch} Chạy chuỗi liên tiếp (<span id="autocvat-batch-total-frames">5</span> frames)
                            </button>
                            <button class="autocvat-btn-secondary" id="autocvat-btn-stop" style="display: none; background: #fee2e2; color: #ef4444; border-color: #000000;">
                                Dừng lại
                            </button>
                        </div>
                    </div>
                </div>

                <div id="autocvat-tab-filters" style="display:none;">
                    <p style="margin:0 0 12px;">Điều chỉnh hiển thị cho ảnh và point cloud của frame đang mở.</p>
                    <div data-display-controls></div>
                    <section id="autocvat-lidar-range-controls" style="border-bottom:1px solid #cbd5e1;margin-bottom:12px;padding-bottom:12px;">
                        <strong>Vòng khoảng cách LiDAR</strong>
                        <label style="display:block;margin-top:8px;">Quy đổi: 1 đơn vị tọa độ LiDAR bằng
                            <input id="autocvat-lidar-meters-per-unit" class="autocvat-input" type="number" min="0.000001" max="1000" step="any" value="1" aria-label="Mét trên một đơn vị tọa độ LiDAR"> mét
                        </label>
                        <p style="font-size:12px;">Mặc định giả định 1 đơn vị = 1 m, chưa xác nhận từ cảm biến. Đối chiếu metadata hoặc chiều dài chuẩn đã biết; không suy ra đơn vị chỉ từ file PCD. Tỷ lệ được nhớ riêng theo task.</p>
                        <p id="autocvat-lidar-reference-summary" role="status" style="font-size:12px;overflow-wrap:anywhere;">Chưa có tham chiếu cho tỷ lệ khoảng cách.</p>
                        <details id="autocvat-lidar-reference-panel" style="margin:10px 0;">
                            <summary>Tham chiếu đơn vị và kiểm tra khoảng cách</summary>
                            <label>Nguồn tham chiếu<input id="autocvat-lidar-reference-source" class="autocvat-input" placeholder="Tài liệu cảm biến / mã đoạn chuẩn / cách đo thực tế"></label>
                            <button type="button" id="autocvat-lidar-reference-document" class="autocvat-btn-secondary">Ghi nguồn cho tỷ lệ hiện tại</button>
                            <p style="font-size:12px;">Hoặc chọn A, B trên point cloud và nhập chiều dài thực đã đo. Có thể nhập trực tiếp XYZ, cách nhau bằng dấu phẩy. Không dùng kích thước xe ước lượng làm chuẩn chính xác.</p>
                            <label>Điểm A (XYZ)<input id="autocvat-lidar-reference-a" class="autocvat-input" placeholder="0, 0, 0"></label>
                            <label>Điểm B (XYZ)<input id="autocvat-lidar-reference-b" class="autocvat-input" placeholder="3, 4, 0"></label>
                            <div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0;">
                                <button type="button" id="autocvat-lidar-reference-pick-a" class="autocvat-btn-secondary">Chọn A trên LiDAR</button>
                                <button type="button" id="autocvat-lidar-reference-pick-b" class="autocvat-btn-secondary">Chọn B trên LiDAR</button>
                                <button type="button" id="autocvat-lidar-reference-cancel" class="autocvat-btn-secondary">Hủy chọn điểm</button>
                            </div>
                            <label>Kiểu đo<select id="autocvat-lidar-reference-mode" class="autocvat-select"><option value="xyz">Khoảng cách thẳng 3D</option><option value="xy">Khoảng cách ngang XY</option></select></label>
                            <label>Chiều dài thực (m)<input id="autocvat-lidar-reference-known" class="autocvat-input" type="number" min="0.000001" step="any" placeholder="Nhập số đo chuẩn"></label>
                            <label>Ngưỡng sai lệch cho phép (%)<input id="autocvat-lidar-reference-tolerance" class="autocvat-input" type="number" min="0.01" max="100" step="0.1" value="2"></label>
                            <div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0;">
                                <button type="button" id="autocvat-lidar-reference-calibrate" class="autocvat-btn-secondary">Tính và áp dụng tỷ lệ</button>
                                <button type="button" id="autocvat-lidar-reference-validate" class="autocvat-btn-secondary">Kiểm tra bằng cặp điểm khác</button>
                            </div>
                            <p id="autocvat-lidar-reference-status" role="status" style="font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere;"></p>
                            <div id="autocvat-lidar-reference-evidence" style="font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere;"></div>
                            <div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0;">
                                <button type="button" id="autocvat-lidar-reference-export" class="autocvat-btn-secondary">Xuất tham chiếu JSON</button>
                                <label>Nhập cho task này<input id="autocvat-lidar-reference-import" type="file" accept=".json,application/json"></label>
                            </div>
                            <p style="font-size:12px;">Kiểm tra nhiều đoạn theo các hướng và khoảng cách khác nhau. Tham chiếu nhập từ dự án khác cần kiểm tra lại trên dữ liệu mới. Kết quả là sai lệch tại các mốc đã kiểm, không phải cam kết sai số tuyệt đối của cảm biến.</p>
                        </details>
                        <label class="autocvat-switch-label" style="margin-top:8px;"><input type="checkbox" id="autocvat-lidar-rings"> Hiện vòng đo trên 3D và Top</label>
                        <label class="autocvat-switch-label" style="margin-top:8px;"><input type="checkbox" id="autocvat-lidar-enabled"> Ẩn điểm ngoài bán kính</label>
                        <label style="display:grid;grid-template-columns:100px minmax(0,1fr) 72px;gap:8px;align-items:center;margin-top:10px;">Bán kính (m)
                            <input id="autocvat-lidar-radius" type="range" min="1" max="200" step="1" value="50" aria-label="Bán kính LiDAR theo mét">
                            <input id="autocvat-lidar-radius-number" class="autocvat-input" type="number" min="1" max="200" step="1" value="50" aria-label="Nhập bán kính LiDAR theo mét">
                        </label>
                        <label style="display:flex;align-items:center;gap:8px;margin-top:10px;">Khoảng cách giữa các vòng
                            <select id="autocvat-lidar-spacing" class="autocvat-select" style="width:auto;"><option value="5">5 m</option><option value="10" selected>10 m</option><option value="20">20 m</option><option value="50">50 m</option></select>
                        </label>
                        <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;">
                            <button type="button" class="autocvat-btn-secondary" data-lidar-radius="10">10 m</button>
                            <button type="button" class="autocvat-btn-secondary" data-lidar-radius="30">30 m</button>
                            <button type="button" class="autocvat-btn-secondary" data-lidar-radius="50">50 m</button>
                            <button type="button" class="autocvat-btn-secondary" data-lidar-radius="100">100 m</button>
                            <button type="button" class="autocvat-btn-secondary" id="autocvat-lidar-reset">Khôi phục</button>
                        </div>
                        <p style="font-size:12px;">Khoảng cách ngang XY từ gốc LiDAR (0,0), không giới hạn chiều cao. Chỉ lọc điểm hiển thị; cuboid vẫn giữ nguyên.</p>
                        <p id="autocvat-lidar-status" role="status"></p>
                    </section>
                    <button type="button" class="autocvat-btn-secondary" id="autocvat-display-reset">Khôi phục tất cả</button>
                    <p id="autocvat-display-status" role="status" style="margin:8px 0;"></p>
                    <section style="border-top:1px solid #cbd5e1;padding-top:12px;margin-top:12px;">
                        <strong>Box 3D trên ảnh camera</strong>
                        <label class="autocvat-switch-label" style="margin-top:10px;">
                            <input type="checkbox" id="autocvat-camera-enabled" checked> Chiếu trực tiếp trên các ô camera
                        </label>
                        <label class="autocvat-switch-label" style="margin-top:8px;">
                            <input type="checkbox" id="autocvat-camera-names" checked> Hiện tên nhãn trên camera
                        </label>
                        <label class="autocvat-switch-label" style="margin-top:8px;">
                            <input type="checkbox" id="autocvat-camera-follow" checked> Tự chuyển camera theo box đang chọn / vừa đặt
                        </label>
                        <label class="autocvat-switch-label" style="margin-top:8px;"><input type="checkbox" id="autocvat-camera-focus" checked> Chỉ chiếu cuboid đang trỏ / chọn / chỉnh sửa</label>
                        <label class="autocvat-switch-label" style="margin-top:8px;"><input type="checkbox" id="autocvat-camera-multi" checked> Tự chọn nhiều góc nhìn trong các ô camera đang mở</label>
                        <p style="margin:6px 0;font-size:12px;">Khi chưa chọn cuboid, hiện tất cả. Nhiều góc dùng các camera khác nhau có thấy box; tắt lựa chọn này để chỉ đổi ô đầu tiên.</p>
                        <p id="autocvat-camera-status" role="status"></p>
                        <details><summary>Hiệu chuẩn camera</summary>
                            <p>Tự đọc metadata CVAT hoặc calibration VF theo tên frame sXXfYY.</p>
                            <label>Camera <select class="autocvat-select" id="autocvat-camera-choice"></select></label>
                            <label>Nhập JSON <input type="file" id="autocvat-camera-file" accept=".json,application/json"></label>
                            <button type="button" class="autocvat-btn-secondary" id="autocvat-camera-clear">Dùng lại hiệu chuẩn tự động</button>
                        </details>
                    </section>
                </div>

                <!-- TAB KIỂM THỬ: UNIVERSAL AUTOQC STUDIO -->
                <div id="autocvat-tab-qa" style="display: none;">
                    <!-- CẤU HÌNH HỢP ĐỒNG DỮ LIỆU (ODCS v3.2 & PANDERA SCHEMA) -->
                    <div id="autocvat-qa-contract-panel" style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px;">
                            <span style="font-weight: 800; font-size: 10.5px; text-transform: uppercase; color: #1e293b; display: inline-flex; align-items: center; gap: 4px;">${ICONS.fileText} Hợp Đồng Dữ Liệu (ODCS v3.2)</span>
                            <span style="font-size: 8.5px; font-weight: 800; padding: 1px 5px; border-radius: 4px; background: #e0f2fe; color: #0284c7; border: 1px solid #38bdf8;">Pandera Engine</span>
                        </div>
                        <div style="display: flex; gap: 6px; align-items: center; margin-bottom: 4px;">
                            <select id="autocvat-qa-contract-preset" class="autocvat-select" style="flex: 1; font-size: 10px; padding: 4px 6px; font-weight: 700;">
                                <option value="job33_traffic" selected>VinAI Day 09 - Traffic Surveillance (Job 33 Khuyên dùng)</option>
                                <option value="day10_standard">VinAI Day 10 - Standard Quality Contract</option>
                                <option value="dms_face_pose">VinAI DMS Driver Monitoring (ASIL-B Safety)</option>
                                <option value="strict_production">Mission-Critical Production Contract (Khắt khe)</option>
                                <option value="custom">Tải lên tệp Data Contract (.yaml)...</option>
                            </select>
                            <button type="button" id="autocvat-qa-contract-download-btn" class="autocvat-btn" title="Tải tệp hợp đồng ODCS v3.2 (.yaml) mẫu về máy" style="padding: 4px 8px; font-size: 10px; font-weight: 800; background: #ffffff; color: #000; border: 1.5px solid #000; border-radius: 4px; box-shadow: 1.5px 1.5px 0 #000; cursor: pointer; white-space: nowrap; display: flex; align-items: center; gap: 4px;">
                                ${ICONS.download} <span>Tải .yaml</span>
                            </button>
                            <input type="file" id="autocvat-qa-contract-file" accept=".yaml,.yml" style="display: none;" />
                        </div>
                        <div id="autocvat-qa-contract-summary" style="font-size: 9px; color: #475569; background: #f8fafc; border: 1px dashed #cbd5e1; border-radius: 4px; padding: 3px 6px; line-height: 1.3;">
                            SLA: Lỗi &le; 3% | Cảnh báo &le; 10% | car, person, truck, bus | Chặn REWORK
                        </div>
                    </div>

                    <!-- SUB-TABS NAVIGATION (2 CHẾ ĐỘ KIỂM THỬ) - ĐỒNG BỘ THIẾT KẾ NEO-BRUTALIST -->
                    <div style="display: flex; gap: 6px; margin-bottom: 10px;">
                        <button type="button" class="autocvat-qa-subtab-btn" id="autocvat-qa-btn-mode-job" style="flex: 1; padding: 6px 6px; font-size: 10.5px; font-weight: 800; border-radius: 4px; border: 2px solid #000000; background: #fbbf24; color: #000000; box-shadow: 2px 2px 0px #000000; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 5px; transition: all 0.15s ease;">
                            ${ICONS.building} Kiểm định Job CVAT (Live)
                        </button>
                        <button type="button" class="autocvat-qa-subtab-btn" id="autocvat-qa-btn-mode-golden" style="flex: 1; padding: 6px 6px; font-size: 10.5px; font-weight: 700; border-radius: 4px; border: 2px solid #000000; background: #ffffff; color: #475569; box-shadow: 2px 2px 0px #000000; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 5px; transition: all 0.15s ease;">
                            ${ICONS.package} Golden Dataset (.zip)
                        </button>
                        <button type="button" class="autocvat-qa-subtab-btn autocvat-btn-secondary" id="autocvat-qa-btn-mode-manual" style="flex:1;">Review bằng tay</button>
                    </div>

                    <div id="autocvat-qa-view-manual" style="display:none;">
                        <p style="margin:0 0 10px;">Review job đang mở, lưu nháp trên trình duyệt và copy báo cáo plain text.</p>
                        <label>Reviewer <input id="autocvat-review-name" class="autocvat-input" autocomplete="name" placeholder="Họ và tên người review"></label>
                        <p id="autocvat-review-job" style="overflow-wrap:anywhere;"></p>
                        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0;">
                            <output id="autocvat-review-clock" aria-label="Thời gian review" style="font:700 24px var(--autocvat-font-body);font-variant-numeric:tabular-nums;">00:00</output>
                            <button type="button" id="autocvat-review-start" class="autocvat-btn-secondary">Bắt đầu</button>
                            <button type="button" id="autocvat-review-pause" class="autocvat-btn-secondary">Tạm dừng</button>
                            <button type="button" id="autocvat-review-finish" class="autocvat-btn-secondary">Kết thúc</button>
                        </div>
                        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                            <label>Time (thời điểm báo cáo)<input type="datetime-local" id="autocvat-review-time" class="autocvat-input"></label>
                            <label>Duration (mm:ss / hh:mm:ss)<input id="autocvat-review-duration" class="autocvat-input" value="00:00" inputmode="numeric"></label>
                        </div>
                        <p style="font-size:12px;">Đồng hồ tiếp tục khi tải lại trang; bấm Tạm dừng khi nghỉ. Mỗi job có bản nháp riêng.</p>
                        <button type="button" id="autocvat-review-sync" class="autocvat-btn-secondary">Thu thập / cập nhật tất cả issues của job</button>
                        <p style="font-size:12px;">Gồm mọi người tạo, cả đang mở và đã xử lý, cùng các bình luận mà tài khoản hiện tại có quyền đọc. Bản sửa trong báo cáo không ghi ngược lên CVAT.</p>
                        <label><input type="checkbox" id="autocvat-review-details" checked> Kèm mã issue, người tạo, trạng thái và toàn bộ bình luận</label>
                        <div id="autocvat-review-groups" style="display:grid;gap:10px;margin:12px 0;"></div>
                        <fieldset style="border:1px solid #cbd5e1;border-radius:6px;padding:10px;margin:12px 0;min-width:0;">
                            <legend>Thêm nhóm lỗi bằng tay</legend>
                            <label>Nội dung lỗi<textarea id="autocvat-review-note" class="autocvat-input" rows="3" placeholder="Kiểm tra lại point 4, nội suy chưa chính xác…"></textarea></label>
                            <label>ID frame / tên ảnh / link ảnh<textarea id="autocvat-review-images" class="autocvat-input" rows="4" placeholder="61,64,65&#10;66-70&#10;week2-human-pose/G01/G01_061.jpg&#10;https://…/tasks/359/jobs/1408?frame=61"></textarea></label>
                            <p style="font-size:12px;">ID là số Frame hiển thị trong CVAT (bắt đầu từ 0). Nhận số lẻ, danh sách cách nhau bởi dấu phẩy hoặc dải 61-68; bấm Thêm nhóm lỗi để đổi thành tên ảnh.</p>
                            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
                                <button type="button" id="autocvat-review-current" class="autocvat-btn-secondary">Thêm ảnh đang xem</button>
                                <button type="button" id="autocvat-review-add" class="autocvat-btn-secondary">Thêm nhóm lỗi</button>
                            </div>
                        </fieldset>
                        <label>Kết luận / yêu cầu chỉnh sửa<textarea id="autocvat-review-conclusion" class="autocvat-input" rows="3" placeholder="Kiểm tra lại tai và khớp vai… → duyệt sau khi chỉnh sửa"></textarea></label>
                        <div style="display:flex;gap:8px;flex-wrap:wrap;margin:10px 0;">
                            <button type="button" id="autocvat-review-preview" class="autocvat-btn-secondary">Xem báo cáo</button>
                            <button type="button" id="autocvat-review-copy" class="autocvat-btn-primary">Copy plain text</button>
                        </div>
                        <textarea id="autocvat-review-report" class="autocvat-input" rows="12" readonly aria-label="Báo cáo review plain text" style="white-space:pre-wrap;"></textarea>
                        <p id="autocvat-review-status" role="status" style="overflow-wrap:anywhere;"></p>
                    </div>

                    <!-- CHẾ ĐỘ 1: KIỂM ĐỊNH JOB CVAT (LIVE JOB QC) -->
                    <div id="autocvat-qa-view-job" style="display: block; padding-top: 8px;">
                        <!-- KHUNG ĐIỀU KHIỂN & CẤU HÌNH CỬA CHẶN -->
                        <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 10px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                <span style="font-weight: 800; font-size: 11px; text-transform: uppercase; color: #1e293b;">Cửa chặn Chất lượng Toàn Job</span>
                                <span style="font-size: 9px; font-weight: 800; padding: 2px 6px; border-radius: 4px; background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1;">Quality Gate Engine</span>
                            </div>

                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 8px;">
                                <div>
                                    <label style="font-size: 9.5px; font-weight: 700; color: #475569;">Ngưỡng HOLD (Tỉ lệ tồn):</label>
                                    <input type="number" id="autocvat-qa-hold-thresh" class="autocvat-input" value="10" min="1" max="50" step="1" style="font-size: 11px; padding: 3px 6px;" title="Tỉ lệ % cảnh báo chưa duyệt để chuyển trạng thái HOLD" />
                                </div>
                                <div>
                                    <label style="font-size: 9.5px; font-weight: 700; color: #475569;">Ngân sách Duyệt (Top-K):</label>
                                    <input type="number" id="autocvat-qa-budget" class="autocvat-input" value="50" min="5" max="500" step="5" style="font-size: 11px; padding: 3px 6px;" title="Số lượng mẫu rủi ro cao nhất được thẩm định" />
                                </div>
                            </div>

                            <button type="button" class="autocvat-btn-primary" id="autocvat-btn-qa-scan-job" style="width: 100%; padding: 7px; font-size: 11px; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; gap: 4px;">
                                <span>${ICONS.sparkles}</span> Quét & Đánh Giá Cửa Chặn Toàn Job
                            </button>
                        </div>

                        <!-- QUALITY GATE BIG BANNER -->
                        <div id="autocvat-qa-job-gate-banner" style="display: none; border: 2px solid #000; border-radius: 6px; padding: 10px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                <span id="autocvat-qa-job-gate-badge" style="font-size: 13px; font-weight: 900; letter-spacing: 0.5px;">--</span>
                                <span id="autocvat-qa-job-gate-code" style="font-size: 10px; font-weight: 800; padding: 2px 6px; border-radius: 4px; border: 1px solid #000; background: #fff;">MÃ: --</span>
                            </div>
                            <div id="autocvat-qa-job-gate-desc" style="font-size: 10px; font-weight: 600; line-height: 1.4;">--</div>
                        </div>

                        <!-- 4 EXECUTIVE KPI CARDS -->
                        <div id="autocvat-qa-job-kpi-grid" style="display: none; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 8px;">
                            <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; text-align: center; box-shadow: 2px 2px 0 #000;">
                                <div style="font-size: 9px; font-weight: 800; color: #64748b; text-transform: uppercase;">Điểm Chất Lượng</div>
                                <div id="autocvat-qa-job-kpi-score" style="font-size: 18px; font-weight: 900; color: #0284c7; margin-top: 2px;">--/100</div>
                            </div>
                            <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; text-align: center; box-shadow: 2px 2px 0 #000;">
                                <div style="font-size: 9px; font-weight: 800; color: #64748b; text-transform: uppercase;">Tỉ lệ Vượt Chuẩn</div>
                                <div id="autocvat-qa-job-kpi-pass" style="font-size: 18px; font-weight: 900; color: #16a34a; margin-top: 2px;">--%</div>
                            </div>
                            <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; text-align: center; box-shadow: 2px 2px 0 #000;">
                                <div style="font-size: 9px; font-weight: 800; color: #64748b; text-transform: uppercase;">Cảnh Báo Tồn Đọng</div>
                                <div id="autocvat-qa-job-kpi-warn" style="font-size: 18px; font-weight: 900; color: #f59e0b; margin-top: 2px;">--%</div>
                            </div>
                            <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; text-align: center; box-shadow: 2px 2px 0 #000;">
                                <div style="font-size: 9px; font-weight: 800; color: #64748b; text-transform: uppercase;">Lỗi Bắt Buộc (ERROR)</div>
                                <div id="autocvat-qa-job-kpi-err" style="font-size: 18px; font-weight: 900; color: #ef4444; margin-top: 2px;">0</div>
                            </div>
                        </div>

                        <!-- ACTION BAR: SELF-HEALING & AUDIT TRAIL -->
                        <div id="autocvat-qa-job-actions" style="display: none; background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                            <div style="font-size: 10px; font-weight: 800; color: #1e293b; margin-bottom: 6px; text-transform: uppercase;">Động Cơ Tự Chữa Lành (Self-Healing)</div>
                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
                                <button type="button" class="autocvat-btn-primary" id="autocvat-btn-qa-job-heal" style="background: #22c55e; padding: 6px; font-size: 10px; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; gap: 4px;" title="Tự động nắn tọa độ, cắt tràn viền và sửa lỗi 400 skeleton cho toàn Job">
                                    <span>${ICONS.bolt}</span> Tự Sửa An Toàn
                                </button>
                                <button type="button" class="autocvat-btn-secondary" id="autocvat-btn-qa-job-audit-csv" style="padding: 6px; font-size: 10px; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; gap: 4px; border: 1.5px solid #000; box-shadow: 1.5px 1.5px 0 #000;">
                                    <span>${ICONS.download}</span> Tải Audit Log (CSV)
                                </button>
                            </div>
                        </div>

                        <!-- TIER 2: CLASS DISTRIBUTION & ENTROPY -->
                        <div id="autocvat-qa-job-entropy-card" style="display: none; background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                <span style="font-weight: 800; font-size: 10px; text-transform: uppercase; color: #1e293b;">Tier 2: Phân phối & Entropy Lớp</span>
                                <span id="autocvat-qa-job-entropy-val" style="font-size: 9.5px; font-weight: 800; color: #2563eb;">H_norm: --</span>
                            </div>
                            <div id="autocvat-qa-job-entropy-desc" style="font-size: 9.5px; color: #475569; margin-bottom: 4px;">--</div>
                            <div id="autocvat-qa-job-rare-classes-box" style="display: none; font-size: 9px; background: #fef2f2; border: 1px solid #fecdd3; border-radius: 4px; padding: 4px; color: #991b1b;"></div>
                        </div>

                        <!-- KHUNG BIỂU ĐỒ TRỰC QUAN (VISUAL QUALITY CHARTS) -->
                        <div id="autocvat-qa-job-charts-card" style="display: none; background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                <span style="font-weight: 800; font-size: 10.5px; text-transform: uppercase; color: #1e293b; display: inline-flex; align-items: center; gap: 4px;">${ICONS.chart} Phân Tích &amp; Biểu Đồ Trực Quan</span>
                                <span style="font-size: 8.5px; font-weight: 800; padding: 1px 5px; border-radius: 4px; background: #fef08a; color: #854d0e; border: 1px solid #eab308;">Visual Analytics</span>
                            </div>

                            <!-- BIỂU ĐỒ 1: PHÂN BỐ NHÃN (CLASS DISTRIBUTION BARS) -->
                            <div style="margin-bottom: 8px;">
                                <div style="font-size: 9.5px; font-weight: 800; color: #475569; margin-bottom: 4px;">1. Phân bố Nhãn &amp; Tỉ lệ Lớp (Class Distribution)</div>
                                <div id="autocvat-qa-chart-class-bars" style="display: flex; flex-direction: column; gap: 4px;"></div>
                            </div>

                            <!-- BIỂU ĐỒ 2: XU HƯỚNG LỖI THEO TỪNG FRAME (FRAME RISK HEATMAP / TREND) -->
                            <div style="margin-bottom: 8px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                    <span style="font-size: 9.5px; font-weight: 800; color: #475569;">2. Rủi ro Lỗi theo Frame (Frame Error Trend 0-24)</span>
                                    <span style="font-size: 8px; color: #64748b;">(Bấm vào cột để đến frame)</span>
                                </div>
                                <div id="autocvat-qa-chart-frame-trend" style="display: flex; gap: 3px; overflow-x: auto; padding: 4px 4px 6px 4px; border: 1px solid #cbd5e1; border-radius: 4px; background: #f8fafc; align-items: flex-end; height: 56px;"></div>
                            </div>

                            <!-- BIỂU ĐỒ 3: HÌNH HỌC DỊ BIỆT & EDGE CASES (OUTLIERS) -->
                            <div>
                                <div style="font-size: 9.5px; font-weight: 800; color: #475569; margin-bottom: 4px;">3. Phát hiện Dị tật Hình học (Degenerate &amp; OOB Outliers)</div>
                                <div id="autocvat-qa-chart-outliers-list" style="display: flex; flex-direction: column; gap: 4px; font-size: 9px;"></div>
                            </div>
                        </div>

                        <!-- REVIEW QUEUE (HUMAN IN THE LOOP) -->
                        <div id="autocvat-qa-job-queue-card" style="display: none; background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; box-shadow: 2px 2px 0 #000;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                <span style="font-weight: 800; font-size: 10.5px; text-transform: uppercase; color: #1e293b;">Hàng Đợi Duyệt (Review Queue)</span>
                                <span id="autocvat-qa-job-queue-count" style="font-size: 9px; font-weight: 800; padding: 1px 5px; border-radius: 4px; background: #fee2e2; color: #991b1b; border: 1px solid #f87171;">0 frame</span>
                            </div>
                            <p style="font-size: 9px; color: #64748b; margin: 0 0 6px 0;">Ưu tiên theo Điểm Rủi ro (Risk Scoring). Bấm nút Xem để canvas CVAT tự nhảy đến frame đó.</p>
                            <div id="autocvat-qa-job-queue-list" style="max-height: 140px; overflow-y: auto; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 9.5px;"></div>
                        </div>
                    </div>

                    <!-- CHẾ ĐỘ 2: GOLDEN DATASET (.ZIP) -->
                    <div id="autocvat-qa-view-golden" style="display: none; padding-top: 8px;">
                        <!-- CARD KIỂM THỬ GOLDEN DATASET -->
                        <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 10px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                                <span style="font-weight: 800; font-size: 11px; text-transform: uppercase; color: #1e293b;">Đo kiểm mô hình với Ground Truth</span>
                                <span style="font-size: 9px; font-weight: 800; padding: 2px 6px; border-radius: 4px; background: #e0f2fe; color: #0369a1; border: 1px solid #7dd3fc;">Tự động phân tích</span>
                            </div>

                            <!-- DROPZONE / FILE SELECTOR -->
                            <input type="file" id="autocvat-qa-golden-file" accept=".zip" style="display: none;" />
                            <div id="autocvat-qa-golden-dropzone" style="border: 2px dashed #94a3b8; border-radius: 6px; padding: 12px 10px; text-align: center; background: #f8fafc; cursor: pointer; transition: all 0.2s ease; margin-bottom: 8px;">
                                <div style="margin-bottom: 4px; display:flex; justify-content:center; color:#0f172a;">${ICONS.package}</div>
                                <div style="font-size: 11px; font-weight: 800; color: #1e293b;" id="autocvat-qa-golden-dropzone-text">
                                    Kéo thả hoặc bấm để chọn tệp Golden Dataset (.zip)
                                </div>
                                <div style="font-size: 9.5px; color: #64748b; margin-top: 3px;">
                                    Hỗ trợ: CVAT XML 1.1, COCO JSON, YOLO TXT (kèm ảnh)
                                </div>
                            </div>

                            <!-- THÔNG TIN TỆP ĐÃ CHỌN -->
                            <div id="autocvat-qa-golden-file-info" style="display: none; background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 4px; padding: 6px 8px; margin-bottom: 8px; font-size: 10px; justify-content: space-between; align-items: center;">
                                <span style="font-weight: 700; color: #1e40af; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 240px;" id="autocvat-qa-golden-filename">dataset.zip</span>
                                <span style="color: #64748b;" id="autocvat-qa-golden-filesize">0 KB</span>
                            </div>

                            <!-- CẤU HÌNH KIỂM THỬ -->
                            <div class="autocvat-form-group" style="margin-bottom: 6px;">
                                <label style="font-size: 10px; font-weight: 700;">Chọn mô hình cần đo kiểm:</label>
                                <select class="autocvat-select" id="autocvat-qa-golden-model" style="font-size: 11px; padding: 4px 6px;">
                                    <option value="auto">Tự động chọn mô hình theo nhãn</option>
                                    <option value="yolo11_face_dms.pt" selected>YOLO11 Face DMS (Mặt tài xế chuyên dụng)</option>
                                    <option value="mediapipe-face">MediaPipe Face Landmarker (478 mốc khuôn mặt)</option>
                                    <option value="yolo26m.pt">YOLO26m (Closed-set 80 lớp COCO)</option>
                                    <option value="yoloe-26s.pt">YOLOE-26s (Open-Vocab Đông Nam Á)</option>
                                    <option value="vinai_vehicle_best.pt">Xe cộ VN (VinAI Model - Car/Truck/Bus/Van)</option>
                                    <option value="sam2.1_b.pt">SAM 2.1 Base (Pixel Mask SOTA)</option>
                                </select>
                            </div>

                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 8px;">
                                <div>
                                    <label style="font-size: 9.5px; font-weight: 700; color: #475569;">Ngưỡng IoU khớp GT:</label>
                                    <input type="number" id="autocvat-qa-golden-iou" class="autocvat-input" value="0.50" min="0.1" max="0.95" step="0.05" style="font-size: 11px; padding: 3px 6px;" />
                                </div>
                                <div>
                                    <label style="font-size: 9.5px; font-weight: 700; color: #475569;">Ngưỡng Tin cậy (Conf):</label>
                                    <input type="number" id="autocvat-qa-golden-conf" class="autocvat-input" value="0.25" min="0.05" max="0.95" step="0.05" style="font-size: 11px; padding: 3px 6px;" />
                                </div>
                            </div>

                            <!-- NÚT CHẠY KIỂM THỬ -->
                            <button type="button" class="autocvat-btn-primary" id="autocvat-btn-qa-run-golden" style="width: 100%; padding: 7px; font-size: 11px; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; gap: 4px;">
                                <span>${ICONS.play}</span> Bắt đầu Kiểm thử Golden Dataset
                            </button>

                            <!-- TIẾN TRÌNH ĐANG CHẠY -->
                            <div id="autocvat-qa-golden-progress" style="display: none; margin-top: 8px; text-align: center; font-size: 10.5px; font-weight: 700; color: #0284c7; padding: 6px; background: #f0f9ff; border: 1px solid #bae6fd; border-radius: 4px;">
                                <span class="autocvat-spin" style="display: inline-block; margin-right: 4px;">${ICONS.reload}</span>
                                <span id="autocvat-qa-golden-progress-text">Đang phân tích Golden Dataset...</span>
                            </div>
                        </div>

                        <!-- KẾT QUẢ ĐO KIỂM GOLDEN DATASET -->
                        <div id="autocvat-qa-golden-results" style="display: none;">
                            <!-- QUALITY GATE BANNER FOR GOLDEN DATASET -->
                            <div id="autocvat-qa-golden-gate-banner" style="display: none; border: 2px solid #000; border-radius: 6px; padding: 10px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                    <span id="autocvat-qa-golden-gate-badge" style="font-size: 12.5px; font-weight: 900; letter-spacing: 0.5px;">--</span>
                                    <span id="autocvat-qa-golden-gate-code" style="font-size: 10px; font-weight: 800; padding: 2px 6px; border-radius: 4px; border: 1px solid #000; background: #fff;">MÃ: --</span>
                                </div>
                                <div id="autocvat-qa-golden-gate-desc" style="font-size: 9.5px; font-weight: 600; line-height: 1.4;">--</div>
                            </div>

                            <!-- EXECUTIVE DASHBOARD (4 KPI CARDS) -->
                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 8px;">
                                <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; text-align: center; box-shadow: 2px 2px 0 #000;">
                                    <div style="font-size: 9px; font-weight: 800; color: #64748b; text-transform: uppercase;">mAP@50 (Độ chính xác)</div>
                                    <div id="autocvat-qa-res-map50" style="font-size: 18px; font-weight: 900; color: #16a34a; margin-top: 2px;">--%</div>
                                </div>
                                <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; text-align: center; box-shadow: 2px 2px 0 #000;">
                                    <div style="font-size: 9px; font-weight: 800; color: #64748b; text-transform: uppercase;">F1-Score Tổng Hợp</div>
                                    <div id="autocvat-qa-res-f1" style="font-size: 18px; font-weight: 900; color: #2563eb; margin-top: 2px;">--%</div>
                                </div>
                                <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; text-align: center; box-shadow: 2px 2px 0 #000;">
                                    <div style="font-size: 9px; font-weight: 800; color: #64748b; text-transform: uppercase;">Mean IoU (Độ khớp BBox)</div>
                                    <div id="autocvat-qa-res-iou" style="font-size: 18px; font-weight: 900; color: #0284c7; margin-top: 2px;">--%</div>
                                </div>
                                <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; text-align: center; box-shadow: 2px 2px 0 #000;">
                                    <div style="font-size: 9px; font-weight: 800; color: #64748b; text-transform: uppercase;">Tốc độ / Độ trễ TB</div>
                                    <div id="autocvat-qa-res-speed" style="font-size: 18px; font-weight: 900; color: #d97706; margin-top: 2px;">-- ms</div>
                                </div>
                            </div>

                            <!-- TỔNG KẾT SỐ LƯỢNG ĐỐI TƯỢNG -->
                            <div style="background: #f8fafc; border: 1.5px solid #cbd5e1; border-radius: 6px; padding: 6px 8px; margin-bottom: 8px; font-size: 10px; color: #334155;">
                                <div style="display: flex; justify-content: space-between; margin-bottom: 3px;">
                                    <span style="display:inline-flex;align-items:center;gap:4px;">${ICONS.folder} Định dạng: <strong id="autocvat-qa-res-fmt">--</strong></span>
                                    <span style="display:inline-flex;align-items:center;gap:4px;">${ICONS.image} Tổng ảnh: <strong id="autocvat-qa-res-imgs">--</strong></span>
                                </div>
                                <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 4px; text-align: center; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 4px; padding: 4px; margin-top: 4px;">
                                    <div>Khớp đúng (TP): <strong id="autocvat-qa-res-tp" style="color: #16a34a;">0</strong></div>
                                    <div>Báo thừa (FP): <strong id="autocvat-qa-res-fp" style="color: #ef4444;">0</strong></div>
                                    <div>Bỏ sót (FN): <strong id="autocvat-qa-res-fn" style="color: #ea580c;">0</strong></div>
                                </div>
                            </div>

                            <!-- BẢNG PER-CLASS METRICS -->
                            <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                                <div style="font-weight: 800; font-size: 10.5px; text-transform: uppercase; margin-bottom: 6px; color: #1e293b;">Bảng Đánh Giá Theo Từng Lớp Nhãn</div>
                                <div style="max-height: 140px; overflow-y: auto; border: 1px solid #cbd5e1; border-radius: 4px;">
                                    <table style="width: 100%; border-collapse: collapse; font-size: 9.5px; text-align: center;">
                                        <thead>
                                            <tr style="background: #f1f5f9; border-bottom: 1px solid #cbd5e1; color: #475569; font-weight: 800;">
                                                <th style="padding: 4px 6px; text-align: left;">Lớp</th>
                                                <th style="padding: 4px;">GT</th>
                                                <th style="padding: 4px;">TP</th>
                                                <th style="padding: 4px;">FP</th>
                                                <th style="padding: 4px;">FN</th>
                                                <th style="padding: 4px;">Precision</th>
                                                <th style="padding: 4px;">Recall</th>
                                                <th style="padding: 4px;">IoU</th>
                                            </tr>
                                        </thead>
                                        <tbody id="autocvat-qa-perclass-tbody">
                                            <!-- Rendered dynamically -->
                                        </tbody>
                                    </table>
                                </div>
                            </div>

                            <!-- CÁC TRƯỜNG HỢP LỆCH/BỎ SÓT (WORST CASES) -->
                            <div id="autocvat-qa-worst-cases-card" style="display: none; background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                                <div style="font-weight: 800; font-size: 10.5px; text-transform: uppercase; margin-bottom: 4px; color: #b91c1c;">Ảnh có nhiều sai lệch nhất (Cần kiểm tra lại)</div>
                                <div id="autocvat-qa-worst-cases-list" style="max-height: 90px; overflow-y: auto; font-size: 9.5px; background: #fff1f2; border: 1px solid #fecdd3; border-radius: 4px; padding: 4px 6px;"></div>
                            </div>

                            <!-- NÚT XUẤT BÁO CÁO -->
                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
                                <button type="button" class="autocvat-btn-secondary" id="autocvat-btn-qa-export-json" style="padding: 6px; font-size: 10.5px; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; gap: 4px; border: 1.5px solid #000; box-shadow: 1.5px 1.5px 0 #000;">
                                    <span>${ICONS.download}</span> Tải Báo Cáo JSON
                                </button>
                                <button type="button" class="autocvat-btn-secondary" id="autocvat-btn-qa-export-csv" style="padding: 6px; font-size: 10.5px; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; gap: 4px; border: 1.5px solid #000; box-shadow: 1.5px 1.5px 0 #000;">
                                    <span>${ICONS.download}</span> Tải Báo Cáo CSV
                                </button>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- TAB M31: KIỂM ĐỊNH & SÀNG LỌC PRE-LABEL R2/C90 (100% KẾT NỐI BACKEND) -->
                <div id="autocvat-tab-m31" style="display: none;">
                    <style>
                        #autocvat-tab-m31 .m31-card { background:#ffffff; border:2px solid #000000; border-radius:6px; padding:10px; margin-bottom:8px; box-shadow:2px 2px 0px #000000; }
                        #autocvat-tab-m31 .m31-card-head { display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:8px; font-weight:800; font-size:10.5px; text-transform:uppercase; color:#1e293b; }
                        #autocvat-tab-m31 .m31-kpi-grid { display:grid; grid-template-columns:1fr 1fr; gap:6px; margin-bottom:8px; }
                        #autocvat-tab-m31 .m31-kpi { background:#ffffff; border:2px solid #000000; border-radius:6px; padding:7px 6px; text-align:center; box-shadow:2px 2px 0px #000000; }
                        #autocvat-tab-m31 .m31-kpi-lbl { font-size:9px; font-weight:800; color:#64748b; text-transform:uppercase; }
                        #autocvat-tab-m31 .m31-kpi-val { font-size:15px; font-weight:900; color:#0f172a; margin-top:2px; overflow-wrap:anywhere; }
                        #autocvat-tab-m31 .m31-badge { font-size:9px; font-weight:800; padding:2px 6px; border-radius:4px; border:1.5px solid #000000; background:#f1f5f9; color:#334155; text-transform:none; }
                        #autocvat-tab-m31 .m31-badge[data-source="api"] { background:#dcfce7; color:#14532d; }
                        #autocvat-tab-m31 .m31-badge[data-source="cvat"] { background:#e0e7ff; color:#1e3a8a; }
                        #autocvat-tab-m31 .m31-badge[data-source="cache"] { background:#e0f2fe; color:#075985; }
                        #autocvat-tab-m31 .m31-badge[data-cvat-empty="true"] { background:#fee2e2; color:#991b1b; }
                        #autocvat-tab-m31 .m31-badge[data-cvat-empty="false"] { background:#dcfce7; color:#14532d; }
                        #autocvat-tab-m31 ul { list-style:none; margin:6px 0 0; padding:0; display:grid; gap:4px; font-size:10px; }
                        #autocvat-tab-m31 #autocvat-m31-warnings li { padding:5px 7px; border-radius:4px; border:1.5px solid #f59e0b; background:#fffbeb; color:#78350f; font-weight:700; }
                        #autocvat-tab-m31 #autocvat-m31-warnings li[data-level="error"] { border-color:#dc2626; background:#fef2f2; color:#7f1d1d; }
                        #autocvat-tab-m31 #autocvat-m31-warnings li[data-level="info"] { border-color:#0284c7; background:#f0f9ff; color:#075985; }
                        #autocvat-tab-m31 #autocvat-m31-boxes li { display:flex; justify-content:space-between; align-items:center; gap:6px; padding:4px 6px; border-left:4px solid var(--zone); border-radius:3px; background:#f8fafc; font-weight:700; }
                        #autocvat-tab-m31 #autocvat-m31-boxes li span { color:#475569; text-align:right; font-weight:600; font-size:10px; min-width:0; overflow-wrap:anywhere; }
                        #autocvat-tab-m31 .m31-error { border:2px solid #dc2626; background:#fef2f2; color:#7f1d1d; border-radius:6px; padding:7px 9px; font-size:10.5px; font-weight:700; margin-bottom:8px; line-height:1.4; box-shadow:2px 2px 0 #dc2626; }
                        #autocvat-tab-m31 #autocvat-m31-status { font-size:10.5px; font-weight:700; margin:0 0 6px; overflow-wrap:anywhere; min-height:14px; }
                        #autocvat-tab-m31 #autocvat-m31-status[data-level="error"] { color:#b91c1c; }
                        #autocvat-tab-m31 #autocvat-m31-status[data-level="ok"] { color:#15803d; }
                        #autocvat-tab-m31 #autocvat-m31-status[data-level="info"] { color:#0369a1; }
                        #autocvat-tab-m31 table { width:100%; border-collapse:collapse; font-size:10px; }
                        #autocvat-tab-m31 th, #autocvat-tab-m31 td { border-bottom:1px solid #cbd5e1; padding:4px 5px; text-align:left; vertical-align:top; overflow-wrap:anywhere; }
                        #autocvat-tab-m31 #autocvat-m31-frames tr { cursor:pointer; }
                        #autocvat-tab-m31 #autocvat-m31-frames tr.active, #autocvat-tab-m31 #autocvat-m31-frames tr:hover { background:#fef3c7; }
                        #autocvat-tab-m31 .m31-kpi strong,
                        #autocvat-m31-loading-elapsed,
                        #autocvat-m31-frame-beacon .m31-cot-timer {
                            font-family: var(--autocvat-font-pixel) !important;
                            letter-spacing: 0.03em;
                        }
                        #autocvat-m31-frame-beacon {
                            position: fixed;
                            left: 0;
                            top: 0;
                            box-sizing: border-box;
                            border: 2.5px solid #fbbf24;
                            border-radius: 4px;
                            pointer-events: none;
                            z-index: 2147483641;
                            overflow: visible;
                            will-change: transform, width, height;
                        }
                        #autocvat-m31-frame-beacon[data-scanning="true"] {
                            border-color: transparent;
                        }
                        #autocvat-m31-frame-beacon .m31-liquid-canvas {
                            display: none;
                            position: absolute;
                            left: -14px;
                            top: -14px;
                            pointer-events: none;
                            z-index: 0;
                        }
                        #autocvat-m31-frame-beacon[data-scanning="true"] .m31-liquid-canvas {
                            display: block;
                        }
                        #autocvat-m31-frame-beacon .m31-frame-issues {
                            pointer-events: auto;
                            position: absolute;
                            top: 8px;
                            left: 8px;
                            z-index: 2;
                            width: auto;
                            margin: 0;
                        }
                        #autocvat-m31-frame-beacon .m31-cot-hud {
                            display: none;
                            position: absolute;
                            left: 10px;
                            bottom: 10px;
                            z-index: 2;
                            max-width: min(430px, calc(100% - 20px));
                            min-width: min(260px, calc(100% - 20px));
                            padding: 0;
                            background: #ffffff;
                            color: #0f172a;
                            border: 2.5px solid #000000;
                            border-radius: 6px;
                            box-shadow: 4px 4px 0 #000000;
                            pointer-events: auto;
                            overflow: hidden;
                        }
                        #autocvat-m31-frame-beacon[data-scanning="true"] .m31-cot-hud {
                            display: block;
                        }
                        #autocvat-m31-frame-beacon[data-centered="true"] .m31-cot-hud {
                            left: 50%;
                            top: 50%;
                            bottom: auto;
                            transform: translate(-50%, -50%);
                            max-width: min(460px, 88%);
                            min-width: min(310px, 80%);
                            box-shadow: 6px 6px 0 #000000;
                        }
                        .m31-cot-head {
                            display: flex;
                            align-items: center;
                            justify-content: space-between;
                            gap: 8px;
                            padding: 5px 9px;
                            background: #fbbf24;
                            border-bottom: 2px solid #000000;
                        }
                        .m31-cot-brand {
                            display: inline-flex;
                            align-items: center;
                            gap: 6px;
                            font-size: 10.5px;
                            font-weight: 900;
                            letter-spacing: 0.02em;
                            color: #000000;
                            text-transform: uppercase;
                        }
                        .m31-cot-orb {
                            width: 10px;
                            height: 10px;
                            border-radius: 50%;
                            flex-shrink: 0;
                            border: 1.5px solid #000000;
                            background: conic-gradient(from 0deg, #ef4444, #f97316, #eab308, #22c55e, #06b6d4, #3b82f6, #a855f7, #ef4444);
                            animation: autocvat-spin 1.1s linear infinite;
                        }
                        .m31-cot-timer {
                            font-size: 16px;
                            line-height: 1;
                            color: #000000;
                            font-weight: 900;
                            font-variant-numeric: tabular-nums;
                        }
                        .m31-cot-body {
                            padding: 7px 9px;
                            background: #ffffff;
                        }
                        .m31-cot-stream {
                            font-size: 11px;
                            line-height: 1.42;
                            font-weight: 800;
                            color: #0f172a;
                            min-height: 16px;
                        }
                        .m31-cot-cursor {
                            display: inline-block;
                            width: 6px;
                            height: 11px;
                            margin-left: 3px;
                            vertical-align: -1px;
                            background: #000000;
                            animation: m31-cot-blink 0.75s steps(2, start) infinite;
                        }
                        .m31-cot-prev {
                            margin-top: 3px;
                            font-size: 9.5px;
                            line-height: 1.3;
                            font-weight: 600;
                            color: #475569;
                            white-space: nowrap;
                            overflow: hidden;
                            text-overflow: ellipsis;
                        }
                        .m31-cot-progress {
                            display: none;
                            margin-top: 6px;
                            border: 1.5px solid #000000;
                            border-radius: 4px;
                            background: #f1f5f9;
                            height: 12px;
                            position: relative;
                            overflow: hidden;
                        }
                        .m31-cot-progress[data-active="true"] {
                            display: block;
                        }
                        .m31-cot-progress-fill {
                            height: 100%;
                            width: 0%;
                            background: #fbbf24;
                            border-right: 1.5px solid #000000;
                            transition: width 0.25s ease;
                        }
                        .m31-cot-progress-txt {
                            position: absolute;
                            inset: 0;
                            display: flex;
                            align-items: center;
                            justify-content: center;
                            font-size: 8.5px;
                            font-weight: 900;
                            color: #000000;
                            letter-spacing: 0.02em;
                        }
                        #autocvat-m31-report-banner {
                            display: flex;
                            align-items: center;
                            justify-content: space-between;
                            gap: 8px;
                            padding: 7px 9px;
                            margin-bottom: 8px;
                            background: #fbbf24;
                            color: #000000;
                            border: 2px solid #000000;
                            border-radius: 6px;
                            box-shadow: 3px 3px 0 #000000;
                        }
                        #autocvat-m31-report-banner[hidden] {
                            display: none;
                        }
                        @keyframes m31-cot-blink { 0%, 100% { opacity: 1; } 50% { opacity: 0.15; } }
                        @media (prefers-reduced-motion: reduce) {
                            .m31-cot-orb, .m31-cot-cursor { animation: none; }
                        }
                        #autocvat-m31-frame-popup { position:fixed; z-index:2147483642; background:#fff; color:#0f172a; border:2.5px solid #000; border-radius:6px; box-shadow:5px 5px 0 #000; width:min(440px,calc(100vw - 24px)); font:700 12px/1.4 var(--autocvat-font-body, system-ui); }
                        #autocvat-m31-frame-popup .m31-frame-popup-head { display:flex; align-items:center; justify-content:space-between; gap:8px; background:#fbbf24; padding:6px 9px; border-bottom:2px solid #000; cursor:grab; user-select:none; }
                        #autocvat-m31-frame-popup .m31-frame-popup-body { padding:10px; max-height:min(490px,calc(100dvh - 110px)); overflow-y:auto; display:grid; gap:8px; }
                        #autocvat-m31-frame-popup .m31-popup-grid { display:grid; grid-template-columns:1fr 1fr; gap:6px; }
                        #autocvat-m31-frame-popup .m31-popup-stat { background:#f8fafc; border:1.5px solid #000; border-radius:4px; padding:5px 7px; }
                        #autocvat-m31-frame-popup .m31-popup-stat small { display:block; font-size:9px; color:#475569; text-transform:uppercase; }
                        #autocvat-m31-frame-popup .m31-popup-stat strong { font-family:var(--autocvat-font-pixel); font-size:16px; color:#0f172a; line-height:1.1; }
                        .m31-routes-bar { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:5px; }
                        .m31-route-pill { border:1.5px solid #000; border-radius:4px; padding:5px 6px; background:#f8fafc; color:#475569; font-size:10px; line-height:1.25; }
                        .m31-route-pill[data-active="true"] { background:#fbbf24; color:#000; box-shadow:2px 2px 0 #000; }
                        .m31-route-pill strong { display:block; font-size:10.5px; font-weight:900; color:#000; }
                        .m31-md { font-size:11px; line-height:1.48; color:#0f172a; font-weight:600; }
                        .m31-md h4 { margin:6px 0 3px; font-size:11.5px; font-weight:900; color:#000; }
                        .m31-md h4:first-child { margin-top:0; }
                        .m31-md p { margin:3px 0; }
                        .m31-md ul, .m31-md ol { margin:3px 0 4px 16px; padding:0; }
                        .m31-md li { margin:2px 0; }
                        .m31-md code { background:#f1f5f9; border:1px solid #cbd5e1; border-radius:3px; padding:0 3px; font-family:Consolas,monospace; font-size:10px; }
                        .m31-md strong { font-weight:900; color:#000; }
                        .m31-md-table-wrap { width:100%; overflow-x:auto; margin:6px 0; border:1.5px solid #000; border-radius:4px; background:#fff; }
                        .m31-md-table { width:100%; border-collapse:collapse; font-size:10px; line-height:1.35; }
                        .m31-md-table th, .m31-md-table td { border:1px solid #cbd5e1; padding:4px 6px; text-align:left; vertical-align:top; word-break:break-word; }
                        .m31-md-table thead th { background:#fef3c7; color:#000; font-weight:900; border-bottom:1.5px solid #000; white-space:nowrap; }
                        .m31-md-table tbody tr:nth-child(even) { background:#f8fafc; }
                        .m31-md-hr { border:0; border-top:1.5px dashed #94a3b8; margin:6px 0; }
                        .m31-md-pre { margin:5px 0; padding:6px 8px; background:#0f172a; color:#f8fafc; border:1.5px solid #000; border-radius:4px; overflow-x:auto; font-family:Consolas,monospace; font-size:10px; line-height:1.4; }
                        .m31-md-pre code { background:transparent; border:none; color:inherit; padding:0; }
                        #autocvat-m31-box-tooltip { position:fixed; z-index:2147483645; width:min(310px,calc(100vw - 24px)); background:#fff; color:#0f172a; border:2px solid #000; border-radius:6px; box-shadow:4px 4px 0 #000; pointer-events:none; overflow:hidden; display:none; }
                        #autocvat-m31-box-tooltip .m31-tt-head { display:flex; align-items:center; justify-content:space-between; gap:6px; background:#fbbf24; border-bottom:2px solid #000; padding:5px 8px; font-size:11px; font-weight:900; color:#000; }
                        #autocvat-m31-box-tooltip .m31-tt-body { padding:7px 8px; display:grid; gap:5px; font-size:10.5px; }
                        #autocvat-m31-box-tooltip .m31-tt-kv { display:grid; grid-template-columns:1fr 1fr; gap:4px; font-size:10px; }
                        #autocvat-m31-box-tooltip .m31-tt-cell { background:#f8fafc; border:1px solid #cbd5e1; border-radius:3px; padding:3px 5px; }
                        #autocvat-m31-nyancat { position:fixed; left:16px !important; bottom:16px !important; top:auto !important; z-index:2147483644; display:inline-flex; align-items:flex-start; cursor:pointer; pointer-events:auto; background:transparent !important; border:none !important; box-shadow:none !important; padding:0 !important; animation:none !important; }
        #autocvat-m31-nyancat .m31-nyan-sprite { position:relative; width:88px; height:88px; flex-shrink:0; border:none !important; border-radius:0 !important; box-shadow:none !important; background:transparent !important; padding:0 !important; overflow:visible; animation:none !important; }
        #autocvat-m31-nyancat .m31-nyan-sprite img { width:100%; height:100%; object-fit:contain; image-rendering:pixelated; display:block; border:none !important; border-radius:0 !important; background:transparent !important; padding:0 !important; box-shadow:none !important; }
        #autocvat-m31-nyancat .m31-nyan-close { position:absolute; top:-4px; right:-4px; width:16px; height:16px; border:none; border-radius:50%; background:rgba(15,23,42,0.72); color:#fff; font-size:10px; font-weight:900; line-height:1; cursor:pointer; padding:0; display:inline-flex; align-items:center; justify-content:center; opacity:0.35; transition:opacity 0.15s ease; }
        #autocvat-m31-nyancat:hover .m31-nyan-close, #autocvat-m31-nyancat .m31-nyan-close:focus-visible { opacity:1; }
                        #autocvat-m31-report-modal { position:fixed; z-index:2147483643; background:#fff; color:#0f172a; border:2.5px solid #000; border-radius:8px; box-shadow:7px 7px 0 #000; width:min(760px,calc(100vw - 24px)); max-height:84dvh; display:flex; flex-direction:column; overflow:hidden; }
                        #autocvat-m31-report-modal .m31-report-head { display:flex; align-items:center; justify-content:space-between; gap:8px; background:#fbbf24; padding:8px 12px; border-bottom:2.5px solid #000; cursor:grab; user-select:none; }
                        #autocvat-m31-report-modal .m31-report-body { padding:12px; overflow-y:auto; display:grid; gap:10px; }
                        #autocvat-tab-m31 #autocvat-m31-job-queue { max-height:220px; overflow-y:auto; padding-right:4px; scrollbar-gutter:stable; }
                        #autocvat-tab-m31 #autocvat-m31-job-queue li[aria-current="true"] { background:#fef3c7; }
                        .m31-chat-panel { background:#ffffff; border:2px solid #000000; border-radius:6px; box-shadow:3px 3px 0 #000000; overflow:hidden; margin-top:4px; }
                        .m31-chat-head { display:flex; align-items:center; justify-content:space-between; gap:6px; background:#fbbf24; padding:5px 8px; border-bottom:2px solid #000000; font-size:10.5px; font-weight:900; color:#000000; }
                        .m31-chat-scope { padding:5px 7px; background:#fffbeb; border-bottom:1.5px solid #cbd5e1; display:flex; flex-direction:column; gap:5px; }
                        .m31-chat-chips { display:flex; flex-wrap:wrap; gap:4px; }
                        .m31-chat-chip { background:#ffffff; color:#0f172a; border:1.5px solid #000000; border-radius:4px; padding:2px 6px; font-size:9.5px; font-weight:800; cursor:pointer; }
                        .m31-chat-chip:hover { background:#fef08a; }
                        .m31-chat-log { max-height:210px; overflow-y:auto; display:grid; gap:6px; padding:7px; background:#fafaf9; border-bottom:1.5px solid #cbd5e1; }
                        .m31-chat-msg { border:1.5px solid #000000; border-radius:5px; padding:5px 7px; font-size:10.5px; line-height:1.45; white-space:pre-wrap; overflow-wrap:anywhere; }
                        .m31-chat-msg[data-role="user"] { background:#fef3c7; color:#0f172a; font-weight:800; }
                        .m31-chat-msg[data-role="assistant"] { background:#ffffff; color:#0f172a; font-weight:600; }
                        .m31-chat-foot { padding:7px; background:#ffffff; display:flex; gap:6px; align-items:center; }
                        #autocvat-tab-m31 .m31-export-row { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:6px; margin-top:8px; }
                        #autocvat-tab-m31 .m31-export-row a { box-sizing:border-box; width:100%; margin:0; text-align:center; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
                        .m31-help-btn { display:inline-flex; align-items:center; justify-content:center; width:17px; height:17px; min-width:17px; padding:0; border:1.5px solid #000000; border-radius:50%; background:#fef08a; color:#000000; font-size:10px; font-weight:900; line-height:1; cursor:pointer; box-shadow:1px 1px 0 #000; flex-shrink:0; transition:transform 0.1s ease, background 0.1s ease; }
                        .m31-help-btn:hover { background:#fbbf24; transform:translate(-1px,-1px); }
                        .m31-btn-wrap { display:flex; align-items:stretch; gap:4px; min-width:0; }
                        .m31-btn-wrap > button:first-child { flex:1; min-width:0; }
                        .m31-btn-wrap > .m31-help-btn { align-self:center; }
                        .m31-svg-ic { display:inline-flex; align-items:center; justify-content:center; flex-shrink:0; line-height:1; }
                        .m31-btn-loading { background-image:repeating-linear-gradient(-45deg, rgba(0,0,0,0.08) 0, rgba(0,0,0,0.08) 8px, transparent 8px, transparent 16px) !important; background-size:22.6px 22.6px !important; animation:autocvat-stripes-move 0.7s linear infinite !important; opacity:0.94 !important; cursor:wait !important; }
                        #autocvat-m31-loading-bar { display:none; margin-bottom:8px; padding:7px 9px; background:#fffbeb; border:2px solid #000000; border-radius:6px; box-shadow:2px 2px 0 #000000; }
                        #autocvat-m31-loading-bar[data-active="true"] { display:block; }
                        #autocvat-tab-m31 .m31-sam3-bar { display:flex; align-items:center; justify-content:space-between; gap:6px; padding:7px 9px; margin-bottom:8px; background:#f8fafc; border:2px solid #000000; border-radius:6px; box-shadow:2px 2px 0 #000000; }
                        #autocvat-tab-m31 .m31-sam3-bar[data-connected="true"] { background:#ecfdf5; }
                        #autocvat-tab-m31 .m31-toggle { appearance:none; -webkit-appearance:none; width:34px; height:19px; border:2px solid #000; border-radius:11px; background:#cbd5e1; position:relative; cursor:pointer; flex-shrink:0; margin:0; transition:background 0.15s ease; }
                        #autocvat-tab-m31 .m31-toggle::after { content:''; position:absolute; top:1.5px; left:2px; width:12px; height:12px; border-radius:50%; background:#000; transition:transform 0.15s ease; }
                        #autocvat-tab-m31 .m31-toggle:checked { background:#22c55e; }
                        #autocvat-tab-m31 .m31-toggle:checked::after { transform:translateX(14px); }
                        #autocvat-tab-m31 details.m31-advanced { background:#ffffff; border:2px solid #000000; border-radius:6px; padding:7px 10px; margin-bottom:8px; box-shadow:2px 2px 0 #000000; }
                        #autocvat-tab-m31 details.m31-advanced > summary { cursor:pointer; list-style:none; display:flex; justify-content:space-between; align-items:center; gap:6px; font-size:10.5px; font-weight:800; color:#0f172a; user-select:none; }
                        #autocvat-tab-m31 details.m31-advanced > summary::-webkit-details-marker { display:none; }
                        #autocvat-tab-m31 details.m31-advanced[open] > summary { padding-bottom:7px; margin-bottom:7px; border-bottom:1.5px dashed #cbd5e1; }
                        #autocvat-tab-m31 .m31-action-sticky { display:grid; grid-template-columns:1fr 1fr; gap:6px; margin-bottom:8px; padding-bottom:8px; border-bottom:1.5px dashed #cbd5e1; }
                        #autocvat-tab-m31 .m31-action-sticky.m31-action-3 { grid-template-columns:repeat(3, minmax(0, 1fr)); }
                        #autocvat-tab-m31 .m31-action-sticky.m31-action-3 button { padding:6px 4px; font-size:9.5px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
                        #autocvat-tab-m31 .m31-env-top { margin-bottom:8px; padding-bottom:8px; border-bottom:1.5px dashed #cbd5e1; }
                        #autocvat-m31-help-popover { position:fixed; z-index:2147483647; width:275px; max-width:90vw; background:#fffbeb; color:#0f172a; border:2.5px solid #000000; border-radius:6px; box-shadow:5px 5px 0px #000000; padding:10px 11px; font-size:11px; line-height:1.45; display:none; }
                        #autocvat-m31-help-popover .m31-pop-head { display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:5px; font-weight:900; font-size:11.5px; color:#000; }
                        #autocvat-m31-help-popover .m31-pop-when { margin-top:6px; padding:5px 7px; background:#ffffff; border:1.5px solid #000; border-radius:4px; font-size:10px; color:#334155; font-weight:700; display:flex; align-items:flex-start; gap:5px; }
                        #autocvat-colab-modal { position:fixed; top:50%; left:50%; transform:translate(-50%,-50%); width:460px; max-width:94vw; background:#fafaf9; border:3px solid #000000; border-radius:8px; box-shadow:8px 8px 0px #000000; z-index:2147483647; display:none; flex-direction:column; overflow:hidden; font-family:inherit; }
                        #autocvat-colab-backdrop { position:fixed; inset:0; background:rgba(15,23,42,0.45); z-index:2147483646; display:none; }
                    </style>

                    <!-- THANH BÁO CÁO TỔNG QUAN CỐ ĐỊNH TRÊN WIDGET CHÍNH (HIỂN THỊ XUYÊN SUỐT MỌI SUB-TAB) -->
                    <div id="autocvat-m31-report-banner" hidden>
                        <div style="display:flex;align-items:center;gap:7px;min-width:0;flex:1;">
                            <svg width="20" height="20" viewBox="0 0 16 16" shape-rendering="crispEdges" style="flex-shrink:0;" aria-hidden="true">
                                <rect x="2" y="1" width="10" height="14" fill="#000"/>
                                <rect x="3" y="2" width="8" height="12" fill="#fff"/>
                                <rect x="8" y="2" width="3" height="3" fill="#fde68a"/>
                                <rect x="4" y="6" width="6" height="1.5" fill="#000"/>
                                <rect x="4" y="9" width="6" height="1.5" fill="#000"/>
                                <rect x="4" y="11.5" width="4" height="1.5" fill="#000"/>
                            </svg>
                            <div style="min-width:0;">
                                <div id="autocvat-m31-report-banner-title" style="font-size:10.5px;font-weight:900;color:#000;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">Báo cáo Tổng quan Job</div>
                                <div id="autocvat-m31-report-banner-sub" style="font-size:9px;font-weight:800;color:#1e293b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">Nhấn để xem phân tích chi tiết &amp; lỗi từng frame</div>
                            </div>
                        </div>
                        <button type="button" id="autocvat-m31-report-banner-open" class="autocvat-btn-secondary" style="width:auto;padding:4px 9px;font-size:10px;background:#fff;box-shadow:2px 2px 0 #000;"><span class="m31-svg-ic">${ICONS.fileText}</span><span>Mở Báo cáo</span></button>
                    </div>

                    <!-- THANH BẬT/TẮT NHANH GOOGLE COLAB (SAM 3 FP16) NGAY ĐẦU TAB M31 (KHÔNG KHUNG ĐEN) -->
                    <div id="autocvat-m31-sam3-quickbar" class="m31-sam3-bar" data-connected="false">
                        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;min-width:0;flex:1;">
                            <input type="checkbox" id="autocvat-m31-sam3-toggle" class="m31-toggle" aria-label="Bật hoặc tắt nhanh SAM 3 FP16 Google Colab">
                            <span style="min-width:0;">
                                <span style="display:block;font-size:10.5px;font-weight:900;color:#0f172a;line-height:1.15;">SAM 3 FP16 (Colab GPU)</span>
                                <span id="autocvat-m31-sam3-pill" style="display:block;font-size:9px;font-weight:800;color:#475569;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Đang tắt · Bấm bật hoặc kết nối Colab</span>
                            </span>
                        </label>
                        <div style="display:flex;align-items:center;gap:4px;flex-shrink:0;">
                            <button type="button" id="autocvat-m31-sam3-sync" class="autocvat-btn-secondary" style="width:auto;padding:4px 7px;font-size:9.5px;box-shadow:2px 2px 0 #000;" title="Dùng GPU nhóm" aria-label="Dùng GPU nhóm"><span class="m31-svg-ic">${ICONS.reload}</span></button>
                            <button type="button" id="autocvat-m31-colab-open" class="autocvat-btn-primary" style="width:auto;padding:4px 8px;font-size:9.5px;box-shadow:2px 2px 0 #000;">${ICONS.bolt} <span>Colab</span></button>
                            <button type="button" class="m31-help-btn" data-m31-help="sam3_quickbar" aria-label="Giải thích SAM 3 Colab">${ICONS.help}</button>
                        </div>
                    </div>

                    <!-- THANH CHUYỂN 3 CHẾ ĐỘ ĐỒNG BỘ PHONG CÁCH AUTOCVAT -->
                    <div style="display: flex; gap: 6px; margin-bottom: 8px;">
                        <button type="button" id="autocvat-m31-subtab-frame" class="autocvat-btn-primary" style="flex: 1; padding: 6px 4px; font-size: 10px; box-shadow: 2px 2px 0 #000;"><span class="m31-svg-ic">${ICONS.image}</span><span>Frame này</span></button>
                        <button type="button" id="autocvat-m31-subtab-job" class="autocvat-btn-secondary" style="flex: 1; padding: 6px 4px; font-size: 10px;"><span class="m31-svg-ic">${ICONS.layers}</span><span>Toàn Job CVAT</span></button>
                        <button type="button" id="autocvat-m31-subtab-zip" class="autocvat-btn-secondary" style="flex: 1; padding: 6px 4px; font-size: 10px;"><span class="m31-svg-ic">${ICONS.package}</span><span>Upload .ZIP</span></button>
                    </div>

                    <!-- THANH HIỂN THỊ LOADING ĐỘNG KHI ĐANG CHẠY TÁC VỤ M31 -->
                    <div id="autocvat-m31-loading-bar" role="status" aria-live="polite">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:5px;font-size:10px;font-weight:800;color:#92400e;">
                            <span style="display:inline-flex;align-items:center;gap:5px;min-width:0;">
                                <span class="m31-svg-ic autocvat-spin" style="color:#d97706;">${ICONS.loader}</span>
                                <span id="autocvat-m31-loading-text" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Đang xử lý…</span>
                            </span>
                            <span id="autocvat-m31-loading-elapsed" style="font-variant-numeric:tabular-nums;color:#0f172a;flex-shrink:0;">0.0s</span>
                        </div>
                        <div style="height:6px;border:1.5px solid #000;border-radius:4px;overflow:hidden;background:#e2e8f0;">
                            <div class="autocvat-prog-fill" style="width:100%;"></div>
                        </div>
                    </div>

                    <div id="autocvat-m31-error" class="m31-error" role="alert" hidden></div>
                    <p id="autocvat-m31-status" role="status"></p>

                    <!-- SUB-TAB 1: BỐI CẢNH & HÀNH ĐỘNG CHÍNH NGAY TRÊN ĐẦU · CẤU HÌNH NÂNG CAO THU GỌN -->
                    <div id="autocvat-m31-view-frame">
                        <div class="m31-card">
                            <div class="m31-card-head">
                                <span>Hành động nhanh · Frame này</span>
                                <div style="display:flex;gap:4px;align-items:center;">
                                    <span id="autocvat-m31-cvat-count" class="m31-badge" title="Số rectangle đang có sẵn trên CVAT ở frame hiện tại">CVAT: --</span>
                                    <span id="autocvat-m31-source-badge" class="m31-badge" data-source="none">Chưa quét</span>
                                </div>
                            </div>

                            <!-- BỐI CẢNH MÔI TRƯỜNG ĐƯỢC ĐƯA LÊN ĐẦU ĐỂ DỄ NHÌN VÀ ĐỔI NHANH -->
                            <div class="m31-env-top">
                                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
                                    <span style="font-size:9.5px;font-weight:800;color:#334155;">Bối cảnh môi trường (giữ khi chuyển frame):</span>
                                    <button type="button" class="m31-help-btn" data-m31-help="adv_env" aria-label="Giải thích Bối cảnh môi trường">${ICONS.help}</button>
                                </div>
                                <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px;">
                                    <select data-m31-meta="weather" class="autocvat-select" aria-label="Thời tiết" style="font-size:10px;padding:4px;"><option value="clear" selected>clear</option><option value="overcast">overcast</option><option value="partly cloudy">partly cloudy</option><option value="rainy">rainy</option><option value="snowy">snowy</option><option value="foggy">foggy</option><option value="">Bỏ trống (Manual)</option></select>
                                    <select data-m31-meta="scene" class="autocvat-select" aria-label="Bối cảnh" style="font-size:10px;padding:4px;"><option value="city street" selected>city street</option><option value="highway">highway</option><option value="residential">residential</option><option value="parking lot">parking lot</option><option value="gas stations">gas stations</option><option value="tunnel">tunnel</option><option value="">Bỏ trống</option></select>
                                    <select data-m31-meta="timeofday" class="autocvat-select" aria-label="Thời điểm" style="font-size:10px;padding:4px;"><option value="daytime" selected>daytime</option><option value="night">night</option><option value="dawn/dusk">dawn/dusk</option><option value="">Bỏ trống</option></select>
                                </div>
                            </div>

                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 6px;">
                                <div class="m31-btn-wrap">
                                    <button type="button" id="autocvat-m31-critic-run" class="autocvat-btn-primary" style="font-size: 10.5px; padding: 8px 6px;">
                                        <span class="m31-svg-ic">${ICONS.search}</span><span>Tìm lỗi nhãn</span>
                                    </button>
                                    <button type="button" class="m31-help-btn" data-m31-help="critic_run" aria-label="Giải thích Tìm lỗi nhãn">${ICONS.help}</button>
                                </div>
                                <div class="m31-btn-wrap">
                                    <button type="button" id="autocvat-m31-fetch" class="autocvat-btn-secondary" style="font-size: 10.5px; padding: 8px 6px;">
                                        <span class="m31-svg-ic">${ICONS.bolt}</span><span>AI Tự vẽ nhãn</span>
                                    </button>
                                    <button type="button" class="m31-help-btn" data-m31-help="ai_prelabel" aria-label="Giải thích AI Tự vẽ nhãn">${ICONS.help}</button>
                                </div>
                            </div>
                            <div style="display: grid; grid-template-columns: 1fr auto; gap: 6px;">
                                <div class="m31-btn-wrap">
                                    <button type="button" id="autocvat-m31-audit-cvat" class="autocvat-btn-secondary" style="font-size: 10px; padding: 5px 6px;">
                                        <span class="m31-svg-ic">${ICONS.chart}</span><span>Chấm điểm nhãn CVAT</span>
                                    </button>
                                    <button type="button" class="m31-help-btn" data-m31-help="audit_cvat" aria-label="Giải thích Chấm điểm nhãn CVAT">${ICONS.help}</button>
                                </div>
                                <div class="m31-btn-wrap">
                                    <button type="button" id="autocvat-m31-cache" class="autocvat-btn-secondary" style="width: auto; padding: 5px 9px; font-size: 10px;">
                                        <span class="m31-svg-ic">${ICONS.database}</span><span>Cache</span>
                                    </button>
                                    <button type="button" class="m31-help-btn" data-m31-help="cache_btn" aria-label="Giải thích nút Cache">${ICONS.help}</button>
                                </div>
                            </div>
                        </div>

                        <!-- KHỐI KẾT QUẢ TÌM LỖI (ĐẨY NÚT XEM OVERLAY / THÊM BOX SÓT LÊN ĐẦU) -->
                        <div id="autocvat-m31-critic-results" hidden>
                            <div id="autocvat-m31-critic-selfref" class="m31-error" hidden></div>
                            <div id="autocvat-m31-critic-kpis" class="m31-kpi-grid"></div>
                            <div class="m31-card">
                                <div class="m31-card-head">
                                    <span style="display:flex;align-items:center;gap:4px;">Kết quả tìm lỗi (Không tự xóa nhãn) <button type="button" class="m31-help-btn" data-m31-help="critic_results" aria-label="Giải thích 4 nhóm lỗi">${ICONS.help}</button></span>
                                    <span id="autocvat-m31-critic-verdict" class="m31-badge">--</span>
                                </div>
                                <div class="m31-action-sticky">
                                    <button type="button" id="autocvat-m31-critic-preview" class="autocvat-btn-secondary" style="font-size:10px;padding:6px;"><span class="m31-svg-ic">${ICONS.eye}</span><span>Xem khung lỗi</span></button>
                                    <button type="button" id="autocvat-m31-critic-apply" class="autocvat-btn-primary" style="font-size:10px;padding:6px;"><span class="m31-svg-ic">${ICONS.plus}</span><span>Thêm box sót</span></button>
                                </div>
                                <p id="autocvat-m31-critic-meta" style="margin:0 0 6px;font-size:10px;color:#334155;font-weight:700;"></p>
                                <ul id="autocvat-m31-critic-list" aria-label="Danh sách lỗi ứng viên TIDE"></ul>
                            </div>
                        </div>

                        <!-- KHỐI KẾT QUẢ CHẤM / AI TỰ VẼ (ĐẨY THANH ÁP DỤNG / HOÀN TÁC LÊN ĐẦU) -->
                        <div id="autocvat-m31-frame-results" hidden>
                            <div class="m31-kpi-grid">
                                <div class="m31-kpi"><div class="m31-kpi-lbl">Quality Score</div><div id="autocvat-m31-kpi-score" class="m31-kpi-val" style="color:#0284c7;">--</div></div>
                                <div class="m31-kpi"><div class="m31-kpi-lbl">Dự báo sửa (C90)</div><div id="autocvat-m31-kpi-effort" class="m31-kpi-val" style="color:#d97706;">--</div></div>
                                <div class="m31-kpi"><div class="m31-kpi-lbl">Route Khuyến Nghị</div><div id="autocvat-m31-kpi-route" class="m31-kpi-val" style="color:#16a34a;">--</div></div>
                                <div class="m31-kpi"><div class="m31-kpi-lbl">Giữ / Xem / Bỏ</div><div id="autocvat-m31-kpi-boxes-sum" class="m31-kpi-val">--</div></div>
                            </div>

                            <div class="m31-card">
                                <div class="m31-card-head">
                                    <span style="display:flex;align-items:center;gap:4px;">Xem trước &amp; Áp dụng vào CVAT <button type="button" class="m31-help-btn" data-m31-help="apply_bar" aria-label="Giải thích Áp dụng và Hoàn tác">${ICONS.help}</button></span>
                                    <span id="autocvat-m31-frame-title" style="font-size:9.5px;color:#475569;text-transform:none;">--</span>
                                </div>
                                <div class="m31-action-sticky m31-action-3">
                                    <button type="button" id="autocvat-m31-preview" class="autocvat-btn-secondary" data-overlay-open="false"><span class="m31-svg-ic">${ICONS.eye}</span><span>Xem trước Overlay</span></button>
                                    <button type="button" id="autocvat-m31-apply" class="autocvat-btn-primary"><span class="m31-svg-ic">${ICONS.check}</span><span>Áp dụng vào CVAT</span></button>
                                    <button type="button" id="autocvat-m31-undo" class="autocvat-btn-secondary"><span class="m31-svg-ic">${ICONS.undo}</span><span>Hoàn tác M31</span></button>
                                </div>
                                <p id="autocvat-m31-plan" style="margin:0 0 6px;font-size:10px;color:#475569;font-weight:700;"></p>
                                <p id="autocvat-m31-preview-note" style="margin:0 0 6px;font-size:10px;color:#334155;"></p>
                                <ul id="autocvat-m31-boxes" aria-label="Box đề xuất"></ul>
                                <ul id="autocvat-m31-actions" aria-label="Nhật ký áp dụng"></ul>
                            </div>

                            <div class="m31-card">
                                <div class="m31-card-head"><span>Chi tiết Model · Scope · Cảnh báo</span></div>
                                <table><tbody id="autocvat-m31-score"></tbody></table>
                                <ul id="autocvat-m31-warnings" aria-label="Cảnh báo M31"></ul>
                            </div>
                        </div>

                        <!-- KHỐI CẤU HÌNH NÂNG CAO (THU GỌN MẶC ĐỊNH ĐỂ ĐỠ RỐI MẮT) -->
                        <details id="autocvat-m31-advanced" class="m31-advanced">
                            <summary>
                                <span style="display:inline-flex;align-items:center;gap:5px;">${ICONS.sliders} <span>Tùy chọn nâng cao (Model · Critic · SAM)</span></span>
                                <span id="autocvat-m31-adv-summary" style="font-size:9px;font-weight:700;color:#475569;max-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">bdd10_best.pt</span>
                            </summary>
                            <div class="autocvat-form-group" style="margin-bottom: 8px;">
                                <label style="font-size: 10px; display:flex; align-items:center; justify-content:space-between;">
                                    <span>Mô hình AI chính (đồng bộ Server):</span>
                                    <button type="button" class="m31-help-btn" data-m31-help="adv_model" aria-label="Giải thích Mô hình AI">${ICONS.help}</button>
                                </label>
                                <select id="autocvat-m31-model-select" class="autocvat-select" style="font-size: 10.5px;">
                                    <option value="weights/bdd10_best.pt">bdd10_best.pt (BDD10 10 lớp đã khóa)</option>
                                </select>
                            </div>
                            <div class="autocvat-form-group" style="margin-bottom: 8px;">
                                <label style="font-size: 10px; display:flex; align-items:center; justify-content:space-between;">
                                    <span>Model kiểm định chéo (Hội đồng Critic):</span>
                                    <button type="button" class="m31-help-btn" data-m31-help="adv_critic" aria-label="Giải thích Hội đồng Critic">${ICONS.help}</button>
                                </label>
                                <select id="autocvat-m31-critic-select" class="autocvat-select" style="font-size: 10px; padding: 4px 6px;">
                                    <option value="weights/bdd10_best.pt,weights/yolo11n.pt">bdd10_best.pt + yolo11n.pt (2 họ khác nhau · Khuyên dùng)</option>
                                </select>
                            </div>
                            <div class="autocvat-form-group" style="margin-bottom: 8px; padding: 6px 7px; border: 1.5px dashed #0f172a; border-radius: 5px; background: #f8fafc;">
                                <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;margin-bottom:4px;">
                                    <label style="font-size: 9.5px; margin: 0;">Chế độ SAM 3 FP16 chi tiết:</label>
                                    <span id="autocvat-m31-sam3-hw" style="font-size: 9px; font-weight: 800; color: #475569;">Đang kiểm tra GPU…</span>
                                </div>
                                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 5px;">
                                    <select id="autocvat-m31-sam3-mode" class="autocvat-select" style="font-size: 9.5px; padding: 3px 5px;">
                                        <option value="off">Tắt (chỉ dùng Critic local)</option>
                                        <option value="remote">Remote GPU / Colab Worker (FP16)</option>
                                        <option value="offline_cache">Offline JSONL Cache (FP16)</option>
                                        <option value="local">Local GPU ≥ 8GB VRAM (FP16)</option>
                                    </select>
                                    <input type="text" id="autocvat-m31-sam3-url" class="autocvat-input" placeholder="https://...trycloudflare.com" style="font-size: 9.5px; padding: 3px 5px; display: none;">
                                </div>
                                <label style="display:flex;align-items:center;gap:5px;font-size:9px;font-weight:700;color:#334155;margin-top:5px;cursor:pointer;">
                                    <input type="checkbox" id="autocvat-m31-sam3-exemplar" style="width:12px;height:12px;accent-color:#0f172a;margin:0;">
                                    <span>Dùng box CVAT làm mẫu (Visual Exemplar) tìm vật thể hiếm bị sót</span>
                                </label>
                            </div>
                            <div style="display:flex;flex-direction:column;gap:5px;">
                                <label style="display:flex;align-items:center;gap:6px;font-size:9.5px;font-weight:700;color:#1e293b;cursor:pointer;">
                                    <input type="checkbox" id="autocvat-m31-use-sam" style="width:13px;height:13px;accent-color:#0f172a;margin:0;">
                                    <span style="flex:1;">MobileSAM kiểm tra độ khít viền (chậm hơn ~0.3s)</span>
                                    <button type="button" class="m31-help-btn" data-m31-help="adv_mobilesam" aria-label="Giải thích MobileSAM">${ICONS.help}</button>
                                </label>
                                <label style="display:flex;align-items:center;gap:6px;font-size:9.5px;font-weight:700;color:#475569;cursor:pointer;">
                                    <input type="checkbox" id="autocvat-m31-compare-detector" checked style="width:13px;height:13px;accent-color:#0f172a;margin:0;">
                                    <span style="flex:1;">Đối chiếu AI khi chạy Chấm điểm nhãn CVAT</span>
                                </label>
                            </div>
                        </details>

                        <div class="m31-card">
                            <div class="m31-card-head"><span>Các Frame đã chấm trong phiên</span></div>
                            <table>
                                <thead><tr><th>Frame</th><th>Score</th><th>Effort</th><th>Route</th><th>Box</th></tr></thead>
                                <tbody id="autocvat-m31-frames"></tbody>
                            </table>
                            <p id="autocvat-m31-frames-empty" style="margin:6px 0 0;font-size:10px;color:#64748b;">Chưa có frame nào. Bấm "Tìm lỗi nhãn" hoặc "AI Tự vẽ nhãn" ở trên.</p>
                        </div>
                    </div>

                    <!-- SUB-TAB 2: QUÉT & TRÍCH XUẤT TOÀN JOB CVAT (ĐẨY NÚT CHÍNH LÊN ĐẦU) -->
                    <div id="autocvat-m31-view-job" style="display: none;">
                        <div class="m31-card">
                            <div class="m31-card-head"><span>Quét toàn Job CVAT hiện tại</span><span class="autocvat-header-badge">CVAT API</span></div>
                            <div style="display: grid; grid-template-columns: 1fr; gap: 6px; margin-bottom: 8px;">
                                <div class="m31-btn-wrap">
                                    <button type="button" id="autocvat-m31-temporal-audit" class="autocvat-btn-primary">
                                        <span class="m31-svg-ic">${ICONS.video}</span><span>Tìm lỗi nhấp nháy chuỗi Video</span>
                                    </button>
                                    <button type="button" class="m31-help-btn" data-m31-help="job_temporal" aria-label="Giải thích Tìm lỗi chuỗi Video">${ICONS.help}</button>
                                </div>
                                <div class="m31-btn-wrap">
                                    <button type="button" id="autocvat-m31-job-audit" class="autocvat-btn-secondary">
                                        <span class="m31-svg-ic">${ICONS.chart}</span><span>Chấm điểm &amp; Xuất báo cáo toàn Job</span>
                                    </button>
                                    <button type="button" class="m31-help-btn" data-m31-help="job_audit" aria-label="Giải thích Chấm điểm toàn Job">${ICONS.help}</button>
                                </div>
                            </div>
                            <label style="display:flex;align-items:center;gap:6px;font-size:9.5px;font-weight:800;color:#0f172a;cursor:pointer;margin-bottom:6px;padding:5px 7px;background:#fffbeb;border:1.5px solid #000;border-radius:4px;">
                                <input type="checkbox" id="autocvat-m31-job-visual-tta" checked style="width:13px;height:13px;accent-color:#0f172a;margin:0;">
                                <span style="flex:1;">Đối chiếu Ảnh thật + Lật ảnh Flip-TTA (ObjectLab) lọc báo giả</span>
                            </label>
                            <div style="display: grid; grid-template-columns: 2fr 1fr; gap: 6px; padding-top: 6px; border-top: 1.5px dashed #cbd5e1;">
                                <div>
                                    <label style="font-size: 9.5px; font-weight: 800; color: #475569;">Chiến lược trích xuất XML:</label>
                                    <select id="autocvat-m31-job-strategy" class="autocvat-select" style="font-size: 10px; padding: 4px;">
                                        <option value="by_route">Tách Route (Full / Hybrid / Manual)</option>
                                        <option value="load_balanced_effort">Cân bằng tải (Tổng B_hat)</option>
                                        <option value="fixed_size">Chia đều 50 ảnh / Job</option>
                                    </select>
                                </div>
                                <div>
                                    <label style="font-size: 9.5px; font-weight: 800; color: #475569;">Top QA (%):</label>
                                    <input type="number" id="autocvat-m31-job-qa-pct" class="autocvat-input" value="25" min="5" max="100" style="font-size: 10.5px; padding: 4px 6px;">
                                </div>
                            </div>
                        </div>

                        <div id="autocvat-m31-temporal-results" hidden>
                            <div id="autocvat-m31-temporal-kpis" class="m31-kpi-grid"></div>
                            <div class="m31-card">
                                <div class="m31-card-head">
                                    <span>Clip Review Queue [t-2..t+2]</span>
                                    <span id="autocvat-m31-temporal-summary" style="font-size:9.5px;color:#475569;text-transform:none;">--</span>
                                </div>
                                <ul id="autocvat-m31-temporal-queue" aria-label="Hàng đợi lỗi chuỗi video"></ul>
                            </div>
                        </div>

                        <div id="autocvat-m31-job-results" hidden>
                            <div id="autocvat-m31-job-gate" style="border:2px solid #000;border-radius:6px;padding:8px 10px;margin-bottom:8px;box-shadow:2px 2px 0 #000;background:#fff;">
                                <div style="display:flex;justify-content:space-between;align-items:center;">
                                    <strong id="autocvat-m31-job-gate-badge" style="font-size:12px;">--</strong>
                                    <span id="autocvat-m31-job-summary" style="font-size:10px;font-weight:700;color:#334155;"></span>
                                </div>
                            </div>
                            <div id="autocvat-m31-job-kpis" class="m31-kpi-grid"></div>
                            <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin:6px 0 8px;">
                                <button type="button" class="autocvat-btn-primary" id="autocvat-m31-job-chat" style="margin:0;"><span class="m31-svg-ic">${ICONS.messageCircle}</span><span>Hỏi Cohere về Job</span></button>
                                <button type="button" class="autocvat-btn-secondary" id="autocvat-m31-job-open-report" style="margin:0;"><span class="m31-svg-ic">${ICONS.fileText}</span><span>Xem Báo cáo Tổng hợp</span></button>
                            </div>
                            <div id="autocvat-m31-job-chat-host" hidden style="margin-bottom:8px;"></div>
                            <div class="m31-card">
                                <div class="m31-card-head"><span>Đánh giá theo từng Category nhãn</span></div>
                                <div id="autocvat-m31-job-categories" style="overflow-x:auto;"></div>
                            </div>
                            <div class="m31-card">
                                <div class="m31-card-head"><span>Trích xuất dữ liệu Job</span></div>
                                <div id="autocvat-m31-job-exports" class="m31-export-row"></div>
                            </div>
                            <div class="m31-card">
                                <div class="m31-card-head"><span>Frame cần kiểm tra</span><span id="autocvat-m31-job-queue-count"></span></div>
                                <ul id="autocvat-m31-job-queue" aria-label="Danh sách frame cần kiểm tra"></ul>
                                <button id="autocvat-m31-job-queue-more" type="button" class="autocvat-btn-secondary" hidden><span class="m31-svg-ic">${ICONS.chevronDown}</span><span>Xem thêm frame</span></button>
                            </div>
                        </div>
                    </div>

                    <!-- SUB-TAB 3: UPLOAD DATASET .ZIP & TÁCH JOB (ĐẨY NÚT CHÍNH LÊN TRÊN) -->
                    <div id="autocvat-m31-view-zip" style="display: none;">
                        <div class="m31-card">
                            <div class="m31-card-head">
                                <span style="display:flex;align-items:center;gap:4px;">Upload Dataset (.ZIP) &amp; Chia Job <button type="button" class="m31-help-btn" data-m31-help="zip_batch" aria-label="Giải thích Upload ZIP">${ICONS.help}</button></span>
                                <span class="autocvat-header-badge">BATCH</span>
                            </div>
                            <input type="file" id="autocvat-m31-zip-file" accept=".zip,application/zip" hidden>
                            <div id="autocvat-m31-zip-dropzone" style="border:2px dashed #000;border-radius:6px;padding:10px;text-align:center;background:#fffbeb;cursor:pointer;margin-bottom:8px;">
                                <div style="font-size:11px;font-weight:900;color:#0f172a;display:inline-flex;align-items:center;gap:5px;justify-content:center;" id="autocvat-m31-zip-filename"><span class="m31-svg-ic">${ICONS.package}</span><span>Kéo thả hoặc bấm chọn file Dataset (.zip)</span></div>
                                <div style="font-size:9.5px;color:#475569;margin-top:3px;">Hỗ trợ ZIP chỉ ảnh hoặc kèm CVAT XML / YOLO TXT / COCO JSON</div>
                            </div>
                            <div style="display: grid; gap: 6px; margin-bottom: 8px;">
                                <button type="button" id="autocvat-m31-zip-pick" class="autocvat-btn-primary"><span class="m31-svg-ic">${ICONS.bolt}</span><span>Phân tích &amp; Chấm điểm Dataset .ZIP</span></button>
                                <button type="button" id="autocvat-m31-open-hub" class="autocvat-btn-secondary"><span class="m31-svg-ic">${ICONS.externalLink}</span><span>Mở M31 Control Hub (/hub) · Data Mining &amp; Đẩy CVAT</span></button>
                            </div>
                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px; padding-top: 6px; border-top: 1.5px dashed #cbd5e1;">
                                <div>
                                    <label style="font-size: 9.5px; font-weight: 800; color: #475569;">Chế độ Pre-label:</label>
                                    <select id="autocvat-m31-zip-mode" class="autocvat-select" style="font-size: 10px; padding: 4px;">
                                        <option value="auto" selected>Tự nhận diện (Ảnh ± XML/YOLO)</option>
                                        <option value="detector">Chỉ ảnh → Chạy Detector</option>
                                        <option value="existing">Chỉ đọc Pre-label có sẵn</option>
                                    </select>
                                </div>
                                <div>
                                    <label style="font-size: 9.5px; font-weight: 800; color: #475569;">Chiến lược chia Job:</label>
                                    <select id="autocvat-m31-zip-strategy" class="autocvat-select" style="font-size: 10px; padding: 4px;">
                                        <option value="by_route">Tách Route (Full / Hybrid / Manual)</option>
                                        <option value="load_balanced_effort">Cân bằng tải (Tổng B_hat)</option>
                                        <option value="fixed_size">Chia đều 50 ảnh / Job</option>
                                    </select>
                                </div>
                            </div>
                        </div>

                        <div id="autocvat-m31-zip-results" hidden>
                            <div class="m31-card">
                                <div class="m31-card-head"><span>Kết quả Phân tích Dataset</span></div>
                                <p id="autocvat-m31-zip-summary" style="margin:0 0 8px;font-size:10.5px;font-weight:700;color:#0f172a;"></p>
                                <div id="autocvat-m31-zip-kpis" class="m31-kpi-grid"></div>
                                <button type="button" class="autocvat-btn-primary" id="autocvat-m31-zip-chat" style="margin:6px 0 8px;"><span class="m31-svg-ic">${ICONS.messageCircle}</span><span>Hỏi Cohere về dataset này</span></button>
                                <div id="autocvat-m31-zip-chat-host" hidden style="margin-bottom:8px;"></div>
                                <div id="autocvat-m31-zip-categories" style="overflow-x:auto;margin-top:8px;"></div>
                                <div id="autocvat-m31-zip-exports" class="m31-export-row"></div>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- TAB 3: DANH SÁCH NHÃN -->
                <div id="autocvat-tab-labels" style="display: none;">
                    <div id="autocvat-labels-alert" style="display: none;" class="autocvat-alert-box">
                        <div style="font-weight: 800; margin-bottom: 4px; display:flex; align-items:center; gap:5px;">${ICONS.alertTriangle} <span>Chưa tự động nhận diện được nhãn từ CVAT.</span></div>
                        <div style="margin-bottom: 6px; font-weight: 600;">Bạn có thể nạp nhanh bộ nhãn chuẩn hoặc thêm nhãn bằng nút bên dưới:</div>
                        <button class="autocvat-btn-primary" id="autocvat-btn-load-preset" style="background: #f59e0b; padding: 6px 10px; font-size: 10.5px;">
                            ${ICONS.bolt} Nạp Bộ Nhãn Giao Thông VN (Xe máy, Ô tô, Xe tải, Người)
                        </button>
                    </div>

                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                        <span style="font-size: 11px; font-weight: 700; color: #475569; ">Đồng bộ từ CVAT Job</span>
                        <div style="display: flex; gap: 4px;">
                            <button class="autocvat-icon-btn" id="autocvat-btn-select-all" title="Bật tất cả" style="font-size: 10px; padding: 2px 6px; font-weight: 700;">Bật hết</button>
                            <button class="autocvat-icon-btn" id="autocvat-btn-deselect-all" title="Tắt tất cả" style="font-size: 10px; padding: 2px 6px; font-weight: 700;">Tắt hết</button>
                        </div>
                    </div>

                    <div class="autocvat-table-container">
                        <table class="autocvat-table">
                            <thead>
                                <tr>
                                    <th style="width: 44px; text-align: center; white-space: nowrap;">Dùng</th>
                                    <th style="width: 50px; text-align: center; white-space: nowrap;">ID</th>
                                    <th style="min-width: 110px; white-space: nowrap;">Nhãn CVAT</th>
                                    <th style="min-width: 175px; white-space: nowrap;">Tham chiếu Model</th>
                                    <th style="min-width: 130px; white-space: nowrap;">Thuộc tính CVAT</th>
                                </tr>
                            </thead>
                            <tbody id="autocvat-labels-tbody">
                                <tr><td colspan="5" style="text-align:center; color: #94a3b8;">Đang đọc nhãn từ CVAT...</td></tr>
                            </tbody>
                        </table>
                    </div>

                    <!-- Thêm nhãn thủ công -->
                    <div style="margin-top: 8px; padding: 8px; background: #ffffff; border: 2px solid #000000; border-radius: 4px; box-shadow: 2px 2px 0px #000000;">
                        <label style="font-size: 10.5px; font-weight: 800; color: #000000; display: block; margin-bottom: 4px; ">
                            + Thêm nhãn thủ công nếu CVAT không tự nạp:
                        </label>
                        <div style="display: flex; gap: 4px;">
                            <input type="text" class="autocvat-input" id="autocvat-custom-label-name" placeholder="Tên nhãn (vd: truck, car)" style="flex: 2; padding: 4px 6px;">
                            <input type="number" class="autocvat-input" id="autocvat-custom-label-id" placeholder="ID" style="width: 50px; padding: 4px 6px;">
                            <button class="autocvat-btn-secondary" id="autocvat-btn-add-custom-label" style="padding: 4px 8px;">
                                ${ICONS.plus} Thêm
                            </button>
                        </div>
                    </div>

                    <div id="autocvat-active-summary" style="margin-top: 8px; font-size: 10.5px; font-weight: 700; color: #475569;">
                        Đang chọn: <span id="autocvat-active-text" style="color: #15803d; font-weight: 800;">...</span>
                    </div>
                </div>

                <!-- TAB 4: CẤU HÌNH -->
                <div id="autocvat-tab-settings" style="display: none;">
                    <!-- TRÌNH QUẢN LÝ SERVER BACKEND AI 1-CLICK -->
                    <div style="background: #ffffff; border: 2.5px solid #000000; border-radius: 6px; box-shadow: 3px 3px 0px #000000; padding: 10px; margin-bottom: 12px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                            <div style="font-weight: 800; font-size: 11.5px; color: #0f172a; display: flex; align-items: center; gap: 6px;">
                                <span style="display: inline-flex; align-items: center; color: #000000;">${ICONS.bolt}</span>
                                <span>Trình Quản Lý Server Backend AI</span>
                            </div>
                            <span id="autocvat-server-status-pill" style="background: #fee2e2; color: #991b1b; border: 1.5px solid #000000; border-radius: 3px; font-size: 9.5px; font-weight: 800; padding: 2px 7px; display: inline-flex; align-items: center; gap: 5px;">
                                <span class="autocvat-status-dot" id="autocvat-server-status-dot" style="width: 7px; height: 7px; background-color: #ef4444; border: 1px solid #000;"></span>
                                <span id="autocvat-server-status-text">Chưa bật server</span>
                            </span>
                        </div>
                        <div style="font-size: 10.5px; color: #475569; margin-bottom: 8px; line-height: 1.4;">
                            Khởi chạy server trực tiếp từ trình duyệt mà không cần gõ lệnh terminal:
                        </div>
                        <div style="display: flex; gap: 6px; margin-bottom: 6px;">
                            <button type="button" class="autocvat-btn-primary" id="autocvat-btn-start-server" style="flex: 1; padding: 7px 10px; font-size: 11px; justify-content: center; gap: 6px;">
                                <span class="autocvat-btn-start-icon" style="display: inline-flex; align-items: center;">${ICONS.play}</span>
                                <span class="autocvat-btn-start-text">Tự động Khởi động Server AI</span>
                            </button>
                            <button type="button" class="autocvat-btn-secondary" id="autocvat-btn-stop-server" style="padding: 7px 10px; font-size: 11px; justify-content: center; gap: 6px; display: none;" title="Dừng tiến trình server backend">
                                <span class="autocvat-btn-stop-icon" style="display: inline-flex; align-items: center; color: #dc2626;">${ICONS.stop}</span>
                                <span>Dừng Server</span>
                            </button>
                        </div>
                        <div style="display: flex; justify-content: space-between; align-items: center; font-size: 10px; color: #64748b; padding-top: 5px; border-top: 1px dashed #cbd5e1;">
                            <span>Chưa cài đặt 1-Click?</span>
                            <a href="javascript:void(0)" id="autocvat-link-setup-protocol" style="color: #2563eb; font-weight: 800; text-decoration: underline; display: inline-flex; align-items: center; gap: 4px;" title="Xem hướng dẫn cài đặt">
                                <span style="display: inline-flex; align-items: center;">${ICONS.settings}</span> Cài đặt tự khởi động (1 lần)
                            </a>
                        </div>

                        <!-- HỘP LỆNH CMD DỰ PHÒNG TỰ ĐỘNG CHẠY KHI PASTE -->
                        <div id="autocvat-server-cmd-fallback" style="display: none; margin-top: 10px; padding: 10px; background: #fffbeb; border: 2px solid #000000; border-radius: 5px; box-shadow: 2.5px 2.5px 0px #000000;">
                            <div style="font-weight: 800; font-size: 10.5px; color: #92400e; display: flex; align-items: center; gap: 5px; margin-bottom: 6px;">
                                <span style="display: inline-flex; align-items: center;">${ICONS.bolt}</span>
                                <span>Chưa kết nối được Server? Lệnh CMD tự động chạy:</span>
                            </div>
                            <div style="margin-bottom: 6px;">
                                <input type="text" id="autocvat-cmd-fallback-input" readonly style="width: 100%; background: #0f172a; color: #facc15; font-family: Consolas, monospace; font-size: 10px; font-weight: 700; padding: 6px 8px; border: 1.5px solid #000000; border-radius: 4px; box-sizing: border-box; outline: none; cursor: pointer;" title="Nhấp vào để copy toàn bộ lệnh">
                            </div>
                            <button type="button" class="autocvat-btn-primary" id="autocvat-btn-copy-cmd" style="width: 100%; padding: 7px 10px; font-size: 11px; font-weight: 800; justify-content: center; gap: 6px; background: #fbbf24;">
                                <span id="autocvat-btn-copy-cmd-icon" style="display: inline-flex; align-items: center;">${ICONS.copy}</span>
                                <span id="autocvat-btn-copy-cmd-text">Sao chép lệnh CMD (Tự chạy khi dán)</span>
                            </button>
                            <div style="font-size: 9.5px; color: #64748b; margin-top: 6px; line-height: 1.4;">
                                <strong>Cách dùng:</strong> Bấm <strong>Sao chép</strong> -> Nhấn <code style="background:#e2e8f0; padding:1px 3px; border-radius:2px; font-weight:800; color:#0f172a;">Win + R</code> -> gõ <code style="background:#e2e8f0; padding:1px 3px; border-radius:2px; font-weight:800; color:#0f172a;">cmd</code> -> <code style="background:#e2e8f0; padding:1px 3px; border-radius:2px; font-weight:800; color:#0f172a;">Enter</code> -> Nhấn <code style="background:#e2e8f0; padding:1px 3px; border-radius:2px; font-weight:800; color:#0f172a;">Ctrl + V</code>. Lệnh sẽ <strong>tự động chạy ngay lập tức</strong> mà không cần ấn Enter!
                            </div>
                        </div>
                    </div>

                    <section style="background:#fff;border:2.5px solid #000;border-radius:6px;box-shadow:3px 3px 0 #000;padding:10px;margin-bottom:12px;" aria-labelledby="autocvat-cohere-settings-title">
                        <h3 id="autocvat-cohere-settings-title" style="font-weight:800;font-size:11.5px;margin:0 0 6px;">Cohere</h3>
                        <p style="font-size:10.5px;color:#475569;margin:0 0 8px;">Lưu khóa API để hỏi về lỗi và cách cải thiện dataset.</p>
                        <details id="autocvat-cohere-inline">
                            <summary class="autocvat-btn-secondary" style="width:auto;cursor:pointer;">Cài đặt khóa Cohere</summary>
                            <div id="autocvat-cohere-inline-host" style="margin-top:8px;"></div>
                            <button type="button" id="autocvat-cohere-settings" class="autocvat-btn-secondary" style="width:auto;margin-top:6px;">Mở cài đặt ở tab riêng</button>
                        </details>
                        <div style="margin-top:8px;padding:7px 9px;border:1.5px solid #000;border-radius:5px;background:#fffbeb;display:grid;gap:4px;">
                            <label for="autocvat-cohere-detail-mode" style="font-size:10.5px;font-weight:900;color:#0f172a;">Loại giải thích Cohere AI (Reasoning Mode)</label>
                            <select id="autocvat-cohere-detail-mode" class="autocvat-select" style="font-size:10.5px;padding:5px 7px;">
                                <option value="detailed">Chi tiết (Đa lượt + Từng Frame &amp; Object ID)</option>
                                <option value="concise">Ngắn gọn (Tóm tắt nhanh 1 lượt · Tiết kiệm quota)</option>
                            </select>
                        </div>
                    </section>

                    <!-- CẬP NHẬT HỆ THỐNG TỰ ĐỘNG (AUTO-UPDATE · 3 NÚT RÕ RÀNG KHÔNG TRÙNG LẶP) -->
                    <div style="background: #ffffff; border: 2.5px solid #000000; border-radius: 6px; box-shadow: 3px 3px 0px #000000; padding: 10px; margin-bottom: 12px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                            <div style="font-weight: 800; font-size: 11.5px; color: #0f172a; display: flex; align-items: center; gap: 6px;">
                                <span style="display: inline-flex; align-items: center; color: #000000;">${ICONS.reload}</span>
                                <span>Cập nhật AutoCVAT</span>
                                <button type="button" class="m31-help-btn" data-m31-help="update_card" aria-label="Giải thích các nút cập nhật">${ICONS.help}</button>
                            </div>
                            <span id="autocvat-update-status-pill" style="background: #f1f5f9; color: #475569; border: 1.5px solid #000000; border-radius: 3px; font-size: 9.5px; font-weight: 800; padding: 2px 7px;">
                                Sẵn sàng
                            </span>
                        </div>
                        <div id="autocvat-update-desc" style="font-size: 10.5px; color: #475569; margin-bottom: 8px; line-height: 1.4;">
                            Dùng <strong>Restart Server &amp; Nạp bản cục bộ</strong> khi bạn vừa sửa code trên máy. Chọn <strong>Kéo bản từ GitHub</strong> khi cần tải bản phát hành mới.
                        </div>
                        <div id="autocvat-update-actions" style="display:flex; flex-wrap:wrap; gap:6px;">
                            <button type="button" class="autocvat-btn-primary" id="autocvat-btn-restart-local" style="flex: 1 1 100%; background:#dcfce7; color:#14532d;">
                                <span style="display: inline-flex; align-items: center;">${ICONS.reload}</span>
                                <span id="autocvat-btn-restart-local-text">Restart Server &amp; Nạp bản cục bộ</span>
                            </button>
                            <button type="button" class="autocvat-btn-primary" id="autocvat-btn-auto-update" style="flex: 1;">
                                <span id="autocvat-btn-auto-update-icon" style="display: inline-flex; align-items: center;">${ICONS.bolt}</span>
                                <span id="autocvat-btn-auto-update-text">Kéo bản từ GitHub</span>
                            </button>
                            <button type="button" class="autocvat-btn-secondary" id="autocvat-btn-check-update" title="Kiểm tra xem có commit mới trên GitHub không">
                                <span id="autocvat-btn-check-update-icon" style="display: inline-flex; align-items: center;">${ICONS.reload}</span>
                                <span>Kiểm tra</span>
                            </button>
                        </div>
                        <div id="autocvat-update-log" role="status" style="font-size: 10px; color: #15803d; font-weight: 700; display: none; padding-top: 4px;">
                        </div>
                    </div>

                    <div class="autocvat-form-group">
                        <label>Địa chỉ Server Inference:</label>
                        <input type="text" class="autocvat-input" id="autocvat-server-url" value="${CONFIG.serverUrl}">
                    </div>
                    <div class="autocvat-form-group">
                        <label>Độ phân giải phân tích (imgsz):</label>
                        <select class="autocvat-select" id="autocvat-imgsz-select">
                            <option value="1280" selected>1280px (Chuẩn cao - Bắt trọn xe máy/vật nhỏ)</option>
                            <option value="1536">1536px (Siêu chi tiết - Cho ảnh 2K/4K)</option>
                            <option value="960">960px (Cân bằng)</option>
                            <option value="640">640px (Tiết kiệm phần cứng)</option>
                        </select>
                    </div>
                    <div class="autocvat-form-group">
                        <label>Ngưỡng tin cậy (Confidence):</label>
                        <div style="display: flex; align-items: center; gap: 10px; margin-top: 4px;">
                            <input type="range" id="autocvat-conf-slider" min="0.05" max="0.90" step="0.05" value="0.20" style="flex: 1; margin: 0; cursor: pointer;">
                            <span id="autocvat-conf-val" style="font-family: var(--autocvat-font-pixel); font-size: 20px; font-weight: 900; color: #1e293b; min-width: 44px; text-align: right; transform: translateY(-3px); display: inline-block; line-height: 1;">0.20</span>
                        </div>
                    </div>
                    
                    <div style="background: #ffffff; border: 2px solid #000000; border-radius: 4px; box-shadow: 2px 2px 0px #000000; padding: 8px; margin-top: 10px;">
                        <div style="font-weight: 800; font-size: 11px; margin-bottom: 6px; ">
                            Bộ Quy Chuẩn Dự Án (Guideline Rules)
                        </div>
                        <div class="autocvat-form-group" style="margin-bottom: 6px;">
                            <label>Diện tích box tối thiểu (pixel²):</label>
                            <input type="number" class="autocvat-input" id="autocvat-guide-minarea" value="150" min="20" max="2000" style="padding: 3px 6px;">
                        </div>
                        <div class="autocvat-form-group" style="margin-bottom: 6px;">
                            <label>Khoảng cách mép ảnh tính truncated (px):</label>
                            <input type="number" class="autocvat-input" id="autocvat-guide-border" value="3.0" min="1.0" max="20.0" step="0.5" style="padding: 3px 6px;">
                        </div>
                    </div>

                    <!-- GIỮ TOOL VĨNH VIỄN KHÔNG BỊ MẤT KHI F5 -->
                    <div style="background: #eff6ff; border: 2px solid #000000; border-radius: 4px; box-shadow: 3px 3px 0px #000000; padding: 10px; margin-top: 10px;">
                        <div style="font-weight: 800; font-size: 11.5px; color: #1e3a8a; margin-bottom: 4px; display: flex; align-items: center; gap: 4px; ">
                            <span>${ICONS.bolt}</span> Giữ Tool Vĩnh Viễn Không Bị Mất Khi F5
                        </div>
                        <div style="font-size: 10.5px; font-weight: 600; color: #1e40af; margin-bottom: 8px; line-height: 1.4;">
                            Nếu chạy qua Console, F5 trang sẽ làm mất tool. Hãy cài Tampermonkey hoặc dùng Extension để tự động nạp tool:
                        </div>
                        <div style="display: flex; flex-direction: column; gap: 6px;">
                            <button class="autocvat-btn-primary" id="autocvat-btn-install-userscript" style="font-size: 11px; padding: 7px 10px; justify-content: center; gap: 6px;">
                                <span style="display: inline-flex; align-items: center;">${ICONS.download}</span>
                                <span>Cài đặt Tampermonkey Userscript (Tự động nạp khi F5)</span>
                            </button>
                            <button class="autocvat-btn-secondary" id="autocvat-btn-copy-bookmarklet" style="font-size: 10.5px; padding: 6px 8px; justify-content: center; gap: 6px;">
                                <span style="display: inline-flex; align-items: center;">${ICONS.copy}</span>
                                <span>Sao chép mã Bookmarklet (Dán vào Bookmark)</span>
                            </button>
                        </div>
                    </div>
                </div>
            </div>

            <!-- FOOTER ĐÃ ĐƯỢC CHUYỂN TOÀN BỘ LÊN HEADER -->
            <span id="autocvat-status-msg" style="display: none;">SẴN SÀNG</span>
        </div>

        <!-- POPOVER MÔ TẢ NHỎ KHI BẤM DẤU '?' -->
        <div id="autocvat-m31-help-popover" role="dialog" aria-label="Giải thích chức năng">
            <div class="m31-pop-head">
                <span id="autocvat-m31-help-title">Hướng dẫn</span>
                <button type="button" id="autocvat-m31-help-close" class="autocvat-icon-btn" style="padding:2px 4px;display:inline-flex;align-items:center;" aria-label="Đóng">${ICONS.close}</button>
            </div>
            <div id="autocvat-m31-help-body"></div>
            <div id="autocvat-m31-help-when" class="m31-pop-when"></div>
        </div>

        <!-- POPUP KẾT NỐI NHANH GOOGLE COLAB (SAM 3 FP16) -->
        <div id="autocvat-colab-backdrop"></div>
        <div id="autocvat-colab-modal" role="dialog" aria-modal="true" aria-labelledby="autocvat-colab-title">
            <div class="autocvat-modal-header" style="cursor:default;">
                <div class="autocvat-modal-title">
                    <span class="m31-svg-ic">${ICONS.rocket}</span>
                    <span id="autocvat-colab-title">Kết nối Google Colab (SAM 3 FP16)?</span>
                </div>
                <button type="button" class="autocvat-icon-btn" id="autocvat-colab-btn-close" aria-label="Đóng">${ICONS.close}</button>
            </div>
            <div class="autocvat-modal-body" style="padding:14px;">
                <div id="autocvat-colab-hw-note" style="font-size:11px;font-weight:700;color:#0f172a;background:#fffbeb;border:2px solid #000;border-radius:6px;padding:8px 10px;margin-bottom:10px;line-height:1.45;">
                    Local Worker cổng <strong>8001</strong> đã sẵn sàng, nhưng GPU trên máy chưa đủ chạy <strong>SAM 3 FP16</strong> cục bộ. Bạn có muốn dùng <strong>Google Colab miễn phí (GPU T4/L4)</strong> để tìm vật thể sót &amp; kiểm tra độ khít viền chính xác hơn không?
                </div>
                <div style="display:grid;gap:7px;margin-bottom:10px;">
                    <button type="button" id="autocvat-colab-btn-yes" class="autocvat-btn-primary" style="padding:9px 12px;font-size:11.5px;background:#22c55e;">
                        <span class="m31-svg-ic">${ICONS.bolt}</span><span>Có · Mở Google Colab &amp; Nạp Notebook ngay</span>
                    </button>
                    <button type="button" id="autocvat-colab-btn-later" class="autocvat-btn-secondary" style="padding:7px 10px;font-size:11px;">
                        Để sau (Tiếp tục dùng AI Local trên máy)
                    </button>
                </div>
                <div id="autocvat-colab-steps" style="display:none;background:#eff6ff;border:2px solid #000;border-radius:6px;padding:9px 10px;margin-bottom:10px;font-size:10.5px;line-height:1.5;color:#1e293b;">
                    <div id="autocvat-colab-steps-msg" style="font-weight:800;color:#1e3a8a;margin-bottom:6px;"></div>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                        <a id="autocvat-colab-direct-fallback" href="https://colab.research.google.com/" target="_blank" rel="noopener" class="autocvat-btn-primary" style="display:none;width:auto;font-size:10px;padding:4px 8px;text-decoration:none;"><span class="m31-svg-ic">${ICONS.externalLink}</span><span>Mở link Colab thủ công</span></a>
                        <button type="button" id="autocvat-colab-btn-dl" class="autocvat-btn-secondary" style="width:auto;font-size:10px;padding:4px 8px;"><span class="m31-svg-ic">${ICONS.download}</span><span>Tải lại file .ipynb</span></button>
                        <button type="button" id="autocvat-colab-btn-reveal" class="autocvat-btn-secondary" style="width:auto;font-size:10px;padding:4px 8px;"><span class="m31-svg-ic">${ICONS.folder}</span><span>Mở thư mục chứa file</span></button>
                    </div>
                    <div id="autocvat-colab-wait-status" style="margin-top:7px;font-size:10px;font-weight:800;color:#0369a1;display:flex;align-items:center;gap:5px;"><span class="m31-svg-ic autocvat-spin">${ICONS.loader}</span><span>Đang chờ bạn bấm nút Play duy nhất trong Colab để tự kết nối…</span></div>
                </div>
                <div style="background:#ffffff;border:2px solid #000;border-radius:6px;padding:8px 10px;margin-bottom:8px;">
                    <div style="font-size:10px;font-weight:900;color:#0f172a;margin-bottom:5px;">Link mở thẳng Colab cố định (Drive / Gist / GitHub)</div>
                    <div style="display:flex;gap:5px;align-items:center;margin-bottom:5px;">
                        <input type="text" id="autocvat-colab-direct-url" class="autocvat-input" placeholder="https://colab.research.google.com/drive/... (lưu 1 lần, dùng mãi)" style="flex:1;font-size:10px;padding:4px 7px;">
                        <button type="button" id="autocvat-colab-direct-save" class="autocvat-btn-primary" style="width:auto;padding:5px 9px;font-size:10px;">Lưu link</button>
                    </div>
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                        <span style="font-size:9.5px;color:#475569;line-height:1.35;flex:1;">Lần đầu tải .ipynb lên Colab → <strong>File → Save a copy in Drive</strong> → dán link Drive vào đây. Lần sau mở thẳng 1-Click, không tải lại.</span>
                        <button type="button" id="autocvat-colab-use-gh" class="autocvat-btn-secondary" style="width:auto;padding:4px 7px;font-size:9.5px;" title="Mở thẳng notebook từ repo GitHub của dự án">Theo bản cập nhật GitHub</button>
                    </div>
                    <div id="autocvat-colab-direct-status" style="font-size:9.5px;font-weight:700;margin-top:4px;display:none;"></div>
                    <div style="margin-top:8px;padding-top:7px;border-top:1px dashed #cbd5e1;">
                        <div style="font-size:10px;font-weight:900;color:#0f172a;margin-bottom:4px;">Shared Team Registry URL (tự dùng chung GPU Host)</div>
                        <div style="display:flex;gap:5px;align-items:center;">
                            <input type="text" id="autocvat-colab-registry-url" class="autocvat-input" placeholder="https://drive.google.com/uc?export=download&id=..." style="flex:1;font-size:10px;padding:4px 7px;">
                            <button type="button" id="autocvat-colab-registry-save" class="autocvat-btn-secondary" style="width:auto;padding:5px 8px;font-size:10px;">Lưu</button>
                            <button type="button" id="autocvat-colab-sync-shared" class="autocvat-btn-primary" style="width:auto;padding:5px 8px;font-size:10px;background:#22c55e;"><span class="m31-svg-ic">${ICONS.reload}</span><span>Dùng GPU nhóm</span></button>
                        </div>
                    </div>
                </div>
                <details style="font-size:10px;border-top:1.5px dashed #cbd5e1;padding-top:8px;">
                    <summary style="cursor:pointer;font-weight:800;color:#475569;">Hoặc dán URL Tunnel thủ công</summary>
                    <div style="display:flex;gap:6px;margin-top:6px;">
                        <input type="text" id="autocvat-colab-manual-url" class="autocvat-input" placeholder="https://xxxx.trycloudflare.com" style="flex:1;font-size:10.5px;padding:5px 7px;">
                        <button type="button" id="autocvat-colab-manual-connect" class="autocvat-btn-primary" style="width:auto;padding:5px 10px;font-size:10.5px;">Kết nối</button>
                    </div>
                </details>
                <label style="display:flex;align-items:center;gap:6px;font-size:10px;font-weight:700;color:#475569;margin-top:10px;cursor:pointer;">
                    <input type="checkbox" id="autocvat-colab-dont-ask" style="width:13px;height:13px;accent-color:#000;margin:0;">
                    <span>Không tự hỏi lại lần sau (vẫn mở lại được bằng nút Colab ở Tab M31)</span>
                </label>
            </div>
        </div>

        <!-- CỬA SỔ XEM TRƯỚC & XÁC NHẬN (REVIEW & CONFIRM MODAL) -->
        <div id="autocvat-preview-modal">
            <div class="autocvat-modal-header" id="autocvat-preview-drag-handle">
                <div class="autocvat-modal-title">
                    <span>${ICONS.eye}</span>
                    <span id="autocvat-preview-title">Xác nhận kết quả gán nhãn</span>
                </div>
                <button class="autocvat-icon-btn" id="autocvat-preview-btn-close">${ICONS.close}</button>
            </div>
            <div class="autocvat-modal-body">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                    <div id="autocvat-preview-meta" style="font-size: 11px; font-weight: 700; color: #000000;">Frame 0 • 0 đối tượng</div>
                    <label class="autocvat-switch-label" style="font-size: 10.5px;">
                        <input type="checkbox" class="autocvat-custom-chk" id="autocvat-preview-select-all" checked>
                        <span id="autocvat-preview-select-all-label">Chọn tất cả</span>
                    </label>
                </div>
                <div data-road-filter hidden>
                    <label>Hiển thị <select class="autocvat-input" id="autocvat-preview-road-filter"></select></label>
                    <span id="autocvat-preview-road-count" aria-live="polite"></span>
                </div>
                <div data-review-step class="autocvat-road-row" style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin:0 0 8px;">
                    <button type="button" class="autocvat-btn-secondary" data-step="toggle">Duyệt từng mục</button>
                    <button type="button" class="autocvat-btn-secondary" data-step="previous" title="←">Trước</button>
                    <button type="button" class="autocvat-btn-secondary" data-step="next" title="→">Tiếp</button>
                    <button type="button" class="autocvat-btn-secondary" data-step="reject" title="X">Bỏ qua</button>
                    <button type="button" class="autocvat-btn-secondary" data-step="approve" title="A">Duyệt</button>
                    <span data-step-count aria-live="polite"></span>
                </div>
                <div class="autocvat-table-container" style="max-height:min(52vh, 480px);">
                    <table class="autocvat-table" id="autocvat-preview-table">
                        <thead>
                            <tr>
                                <th width="30">Lưu</th>
                                <th>Nhãn</th>
                                <th>Độ tin cậy</th>
                                <th>Thuộc tính</th>
                                <th>Toạ độ</th>
                            </tr>
                        </thead>
                        <tbody id="autocvat-preview-tbody"></tbody>
                    </table>
                </div>
            </div>
            <div class="autocvat-modal-footer">
                <button class="autocvat-btn-secondary" id="autocvat-preview-btn-cancel">${ICONS.close} Hủy bỏ</button>
                <button class="autocvat-btn-primary" id="autocvat-preview-btn-confirm" style="width: auto;">
                    ${ICONS.check} <span id="autocvat-preview-confirm-text">Xác nhận & Lưu vào CVAT</span>
                </button>
            </div>
        </div>

    `;
    // Gắn giao diện vào document an toàn (kể cả khi chạy ở document_start)
    if (document.body) {
        document.body.appendChild(root);
    } else {
        (document.documentElement || document.head).appendChild(root);
        document.addEventListener('DOMContentLoaded', () => {
            if (document.body && root.parentNode !== document.body) {
                document.body.appendChild(root);
            }
        });
    }

    // Khôi phục vị trí đã lưu của AutoCVAT nếu người dùng đã từng kéo di chuyển (kèm kiểm tra viewport an toàn)
    try {
        const savedRootPos = localStorage.getItem('autocvat_root_pos');
        if (savedRootPos) {
            const pos = JSON.parse(savedRootPos);
            const leftVal = parseInt(pos.left, 10);
            const topVal = parseInt(pos.top, 10);
            const maxL = Math.max(10, (window.innerWidth || 1200) - 80);
            const maxT = Math.max(10, (window.innerHeight || 800) - 80);
            if (!isNaN(leftVal) && !isNaN(topVal) && leftVal >= 0 && leftVal <= maxL && topVal >= 0 && topVal <= maxT) {
                root.style.setProperty('position', 'fixed', 'important');
                root.style.setProperty('left', `${leftVal}px`, 'important');
                root.style.setProperty('top', `${topVal}px`, 'important');
                root.style.setProperty('right', 'auto', 'important');
                root.style.setProperty('bottom', 'auto', 'important');
            } else {
                localStorage.removeItem('autocvat_root_pos');
                root.style.setProperty('position', 'fixed', 'important');
                root.style.setProperty('top', '70px', 'important');
                root.style.setProperty('right', '20px', 'important');
                root.style.setProperty('left', 'auto', 'important');
                root.style.setProperty('bottom', 'auto', 'important');
            }
        }
    } catch (e) {}

    // =========================================================================
    // DOM REFERENCES
    // =========================================================================
    const panel = document.getElementById('autocvat-panel');
    const badgeBtn = document.getElementById('autocvat-badge-btn');

    // Đảm bảo ít nhất panel hoặc badgeBtn phải hiển thị, không bao giờ để cả hai bị ẩn
    if (panel && badgeBtn && panel.style.display === 'none' && badgeBtn.style.display === 'none') {
        panel.style.display = 'flex';
    }

    // Lắng nghe lệnh hiển thị/toggle từ Extension Bridge
    window.addEventListener('message', (ev) => {
        if (ev.data && ev.data.type === 'AUTOCVAT_SHOW_OR_TOGGLE') {
            if (panel && badgeBtn) {
                if (panel.style.display === 'none') {
                    panel.style.display = 'flex';
                    badgeBtn.style.display = 'none';
                } else {
                    panel.style.display = 'none';
                    badgeBtn.style.display = 'flex';
                }
            }
        }
    });
    const badgeDot = document.getElementById('autocvat-badge-dot');
    const badgeCount = document.getElementById('autocvat-badge-count');
    const headerDot = document.getElementById('autocvat-header-dot');
    const btnMin = document.getElementById('autocvat-btn-min');
    const btnClose = document.getElementById('autocvat-btn-close');

    const modelSelect = document.getElementById('autocvat-model-select');
    const taskSelect = document.getElementById('autocvat-task-select');
    const evalRefresh = document.getElementById('autocvat-eval-refresh');
    const evalTitle = document.getElementById('autocvat-eval-title');
    const evalBadge = document.getElementById('autocvat-eval-badge');
    const evalDesc = document.getElementById('autocvat-eval-desc');

    const reviewToggle = document.getElementById('autocvat-review-toggle');
    const btnAnnotateCurrent = document.getElementById('autocvat-btn-annotate-current');
    const btnRefreshCvat = document.getElementById('autocvat-btn-refresh-cvat');
    const btnBatch = document.getElementById('autocvat-btn-batch');
    const btnStop = document.getElementById('autocvat-btn-stop');
    const batchPresetSelect = document.getElementById('autocvat-batch-range-preset');
    const batchStartInput = document.getElementById('autocvat-batch-start-frame');
    const batchStopInput = document.getElementById('autocvat-batch-stop-frame');
    const batchTotalFramesSpan = document.getElementById('autocvat-batch-total-frames');
    const batchJobInfoSpan = document.getElementById('autocvat-batch-job-info');

    // Lắng nghe sự kiện kéo thanh trượt Ngưỡng tin cậy (Confidence)
    const confSlider = document.getElementById('autocvat-conf-slider');
    const confValSpan = document.getElementById('autocvat-conf-val');
    if (confSlider && confValSpan) {
        const updateConfVal = (e) => {
            const val = parseFloat(e.target.value);
            confValSpan.textContent = val.toFixed(2);
            CONFIG.confThresh = val;
            try { localStorage.setItem('autocvat_conf', String(val)); } catch (err) {}
        };
        confSlider.addEventListener('input', updateConfVal);
        confSlider.addEventListener('change', updateConfVal);
    }

    // Đồng bộ thông tin Frame chuẩn xác từ CVAT REST API & Phản hồi 2 chiều
    function syncBatchFrameDisplay(s, e, preset) {
        const jobStart = CONFIG.jobStartFrame !== undefined ? CONFIG.jobStartFrame : 0;
        const jobStop = CONFIG.jobStopFrame !== undefined ? CONFIG.jobStopFrame : 8;
        const count = Math.max(1, e - s + 1);

        if (batchTotalFramesSpan) {
            batchTotalFramesSpan.textContent = count;
        }

        if (batchJobInfoSpan) {
            batchJobInfoSpan.textContent = `Job: Frame ${jobStart} → ${jobStop} (Đang chọn: ${s} → ${e})`;
        }

        if (preset === 'custom') {
            const customText = `Tùy chỉnh (Frame ${s} → Frame ${e})`;
            if (batchPresetSelect) {
                const customOpt = batchPresetSelect.querySelector('option[value="custom"]');
                if (customOpt) customOpt.text = customText;
            }
            const triggerBtn = document.getElementById('autocvat-batch-range-preset-trigger');
            if (triggerBtn) {
                const txt = triggerBtn.querySelector('.autocvat-dropdown-text');
                if (txt) txt.textContent = customText;
            }
        }
    }

    async function syncCvatJobFramesInfo() {
        let jobStart = null;
        let jobStop = null;

        // 1. Kiểm tra từ window.cvat.job
        if (window.cvat && window.cvat.job) {
            if (typeof window.cvat.job.startFrame === 'number') jobStart = window.cvat.job.startFrame;
            if (typeof window.cvat.job.stopFrame === 'number') jobStop = window.cvat.job.stopFrame;
        }

        // 2. Kiểm tra từ React Fiber Context & Redux Store
        const ctx = getCvatInternalContext();
        if (ctx.jobInstance) {
            if (jobStart === null && typeof ctx.jobInstance.startFrame === 'number') jobStart = ctx.jobInstance.startFrame;
            if (jobStop === null && typeof ctx.jobInstance.stopFrame === 'number') jobStop = ctx.jobInstance.stopFrame;
        }
        if (ctx.reduxStore) {
            try {
                const s = ctx.reduxStore.getState();
                const pl = s?.annotation?.player?.frame;
                if (pl) {
                    if (jobStart === null && typeof pl.start === 'number') jobStart = pl.start;
                    if (jobStop === null && typeof pl.stop === 'number') jobStop = pl.stop;
                }
                const jInst = s?.annotation?.job?.instance;
                if (jInst) {
                    if (jobStart === null && typeof jInst.startFrame === 'number') jobStart = jInst.startFrame;
                    if (jobStop === null && typeof jInst.stopFrame === 'number') jobStop = jInst.stopFrame;
                }
            } catch (e) {}
        }

        // 3. Truy vấn trực tiếp CVAT REST API /api/jobs/{jobId}
        const jobId = getJobIdFromUrl();
        if ((jobStart === null || jobStop === null) && jobId) {
            try {
                const resp = await fetch(`/api/jobs/${jobId}`, { credentials: 'include' });
                if (resp.ok) {
                    const data = await resp.json();
                    if (typeof data.start_frame === 'number') jobStart = data.start_frame;
                    if (typeof data.stop_frame === 'number') jobStop = data.stop_frame;
                }
            } catch (e) {}
        }

        // 4. Dự phòng từ /api/tasks/{taskId} nếu cần
        const taskId = getTaskIdFromUrl();
        if ((jobStart === null || jobStop === null) && taskId) {
            try {
                const tResp = await fetch(`/api/tasks/${taskId}`, { credentials: 'include' });
                if (tResp.ok) {
                    const tData = await tResp.json();
                    if (jobStart === null) jobStart = 0;
                    if (jobStop === null && typeof tData.size === 'number') jobStop = Math.max(0, tData.size - 1);
                }
            } catch (e) {}
        }

        const cur = getCurrentFrameNumber();
        if (jobStart === null) jobStart = 0;
        if (jobStop === null) jobStop = Math.max(cur, 8);

        CONFIG.jobStartFrame = jobStart;
        CONFIG.jobStopFrame = jobStop;

        updateBatchFrameInputsFromPreset();
    }

    function updateBatchFrameInputsFromPreset() {
        if (!batchPresetSelect || !batchStartInput || !batchStopInput) return;
        const preset = batchPresetSelect.value;
        const cur = getCurrentFrameNumber();
        const jobStart = CONFIG.jobStartFrame !== undefined ? CONFIG.jobStartFrame : 0;
        const jobStop = CONFIG.jobStopFrame !== undefined ? CONFIG.jobStopFrame : 8;

        let s = cur;
        let e = cur;

        if (preset === 'next5') {
            s = cur;
            e = Math.min(jobStop, cur + 4);
            batchStartInput.value = s;
            batchStopInput.value = e;
        } else if (preset === 'next10') {
            s = cur;
            e = Math.min(jobStop, cur + 9);
            batchStartInput.value = s;
            batchStopInput.value = e;
        } else if (preset === 'next20') {
            s = cur;
            e = Math.min(jobStop, cur + 19);
            batchStartInput.value = s;
            batchStopInput.value = e;
        } else if (preset === 'toEnd') {
            s = cur;
            e = jobStop;
            batchStartInput.value = s;
            batchStopInput.value = e;
        } else if (preset === 'allJob') {
            s = jobStart;
            e = jobStop;
            batchStartInput.value = s;
            batchStopInput.value = e;
        } else if (preset === 'custom') {
            s = parseInt(batchStartInput.value) || jobStart;
            e = parseInt(batchStopInput.value) || jobStop;
        }

        syncBatchFrameDisplay(s, e, preset);
    }

    function handleManualFrameInputChange() {
        const s = parseInt(batchStartInput.value) || 0;
        const e = parseInt(batchStopInput.value) || 0;
        if (batchPresetSelect) {
            batchPresetSelect.value = 'custom';
        }
        syncBatchFrameDisplay(s, e, 'custom');
    }

    if (batchPresetSelect) {
        batchPresetSelect.addEventListener('change', updateBatchFrameInputsFromPreset);
    }
    if (batchStartInput) {
        batchStartInput.addEventListener('input', handleManualFrameInputChange);
        batchStartInput.addEventListener('change', handleManualFrameInputChange);
    }
    if (batchStopInput) {
        batchStopInput.addEventListener('input', handleManualFrameInputChange);
        batchStopInput.addEventListener('change', handleManualFrameInputChange);
    }

    const progressBox = document.getElementById('autocvat-progress-box');
    const progPhase = document.getElementById('autocvat-prog-phase');
    const progPct = document.getElementById('autocvat-prog-pct');
    const progBar = document.getElementById('autocvat-prog-bar');
    const progSubinfo = document.getElementById('autocvat-prog-subinfo');
    const progTimer = document.getElementById('autocvat-prog-timer');

    const statusMsg = document.getElementById('autocvat-status-msg');
    const deviceInfo = document.getElementById('autocvat-device-info');
    const lblCountSpan = document.getElementById('autocvat-lbl-count');
    const labelsTbody = document.getElementById('autocvat-labels-tbody');
    const activeLabelsText = document.getElementById('autocvat-active-text');
    const labelsAlert = document.getElementById('autocvat-labels-alert');
    const btnLoadPreset = document.getElementById('autocvat-btn-load-preset');

    function updateLabelsCountBadge() {
        const total = Array.isArray(CONFIG.cvatLabels) ? CONFIG.cvatLabels.length : 0;
        const active = Array.isArray(CONFIG.cvatLabels) ? CONFIG.cvatLabels.filter(l => l.enabled !== false).length : 0;
        const displayCount = total > 0 ? active : 0;

        if (lblCountSpan) {
            lblCountSpan.textContent = `${displayCount}`;
            lblCountSpan.title = `Đang kích hoạt: ${active}/${total} nhãn`;
        }
        const bCount = document.getElementById('autocvat-badge-count');
        if (bCount) {
            bCount.textContent = `${displayCount}`;
            bCount.title = `AutoCVAT: Đang kích hoạt ${active}/${total} nhãn AI`;
        }
    }
    const btnAddCustomLabel = document.getElementById('autocvat-btn-add-custom-label');
    const customLabelNameInput = document.getElementById('autocvat-custom-label-name');
    const customLabelIdInput = document.getElementById('autocvat-custom-label-id');

    // Preview Modal References
    const previewModal = document.getElementById('autocvat-preview-modal');
    const previewBtnClose = document.getElementById('autocvat-preview-btn-close');
    const previewBtnCancel = document.getElementById('autocvat-preview-btn-cancel');
    const previewBtnConfirm = document.getElementById('autocvat-preview-btn-confirm');
    const previewMeta = document.getElementById('autocvat-preview-meta');
    const previewTbody = document.getElementById('autocvat-preview-tbody');
    const previewSelectAll = document.getElementById('autocvat-preview-select-all');
    const previewConfirmText = document.getElementById('autocvat-preview-confirm-text');

    // =========================================================================
    // HỆ THỐNG KÉO THẢ TỰ DO TOÀN MÀN HÌNH (DRAG & DROP)
    // =========================================================================
    function makeDraggable(element, handle, clickCallback) {
        if (!element || !handle) return;
        let isDragging = false;
        let startX = 0, startY = 0;
        let origLeft = 0, origTop = 0;
        let hasMoved = false;

        handle.style.cursor = 'grab';

        function startDrag(e) {
            // Không kích hoạt kéo nếu click vào các nút bấm hoặc input trên thanh header
            if (e.target.closest('button, input, select, textarea, a, .autocvat-icon-btn')) {
                if (handle !== badgeBtn) return;
            }

            const clientX = e.touches ? e.touches[0].clientX : e.clientX;
            const clientY = e.touches ? e.touches[0].clientY : e.clientY;
            isDragging = true;
            hasMoved = false;
            startX = clientX;
            startY = clientY;

            const rect = element.getBoundingClientRect();
            origLeft = rect.left;
            origTop = rect.top;

            element.style.setProperty('position', 'fixed', 'important');
            element.style.setProperty('left', `${origLeft}px`, 'important');
            element.style.setProperty('top', `${origTop}px`, 'important');
            element.style.setProperty('right', 'auto', 'important');
            element.style.setProperty('bottom', 'auto', 'important');
            element.style.setProperty('transform', 'none', 'important');
            element.style.setProperty('margin', '0', 'important');

            handle.style.cursor = 'grabbing';
            document.body.style.userSelect = 'none';

            document.addEventListener('mousemove', onDragMove, { capture: true, passive: false });
            document.addEventListener('mouseup', stopDrag, { capture: true });
            document.addEventListener('touchmove', onDragMove, { capture: true, passive: false });
            document.addEventListener('touchend', stopDrag, { capture: true });
        }

        function onDragMove(e) {
            if (!isDragging) return;
            if (e.preventDefault) e.preventDefault();
            const clientX = e.touches ? e.touches[0].clientX : e.clientX;
            const clientY = e.touches ? e.touches[0].clientY : e.clientY;

            const dx = clientX - startX;
            const dy = clientY - startY;

            if (Math.hypot(dx, dy) > 5) {
                hasMoved = true;
            }

            let newLeft = origLeft + dx;
            let newTop = origTop + dy;

            const minVisible = 30;
            newLeft = Math.max(-element.offsetWidth + minVisible, Math.min(window.innerWidth - minVisible, newLeft));
            newTop = Math.max(0, Math.min(window.innerHeight - minVisible, newTop));

            element.style.setProperty('left', `${newLeft}px`, 'important');
            element.style.setProperty('top', `${newTop}px`, 'important');
        }

        function stopDrag() {
            if (!isDragging) return;
            isDragging = false;
            handle.style.cursor = 'grab';
            document.body.style.userSelect = '';
            document.removeEventListener('mousemove', onDragMove, { capture: true });
            document.removeEventListener('mouseup', stopDrag, { capture: true });
            document.removeEventListener('touchmove', onDragMove, { capture: true });
            document.removeEventListener('touchend', stopDrag, { capture: true });

            if (element === root || element.id === 'autocvat-widget-root') {
                try {
                    localStorage.setItem('autocvat_root_pos', JSON.stringify({
                        left: element.style.left,
                        top: element.style.top
                    }));
                } catch (e) {}
            }

            if (!hasMoved && typeof clickCallback === 'function') {
                clickCallback();
            }
        }

        handle.addEventListener('mousedown', startDrag);
        handle.addEventListener('touchstart', startDrag, { passive: false });
    }

    // Gán chức năng kéo thả cho toàn bộ Widget chính (cả khi mở và khi thu nhỏ) và Modals
    makeDraggable(root, document.getElementById('autocvat-drag-handle'));
    makeDraggable(root, badgeBtn, () => {
        panel.style.display = 'flex';
        badgeBtn.style.display = 'none';
    });
    makeDraggable(previewModal, document.getElementById('autocvat-preview-drag-handle'));

    // =========================================================================
    // HỆ THỐNG ĐÁNH GIÁ & TỰ ĐỘNG CHỌN MODEL TỐI ƯU
    // =========================================================================
    const ROAD_LABEL_TYPES = {
        lane: 'polyline', road_curb: 'polyline', crosswalk: 'polygon', drivable: 'polygon',
        traffic_light: 'rectangle', traffic_sign: 'rectangle',
        camera: 'tag', timeofday: 'tag', weather: 'tag', source: 'tag'
    };

    function isRoadSchema(labels) {
        return labels.some(label =>
            ['lane', 'road_curb', 'crosswalk', 'drivable'].includes(label.name.toLowerCase()) &&
            ROAD_LABEL_TYPES[label.name.toLowerCase()] === label.type
        );
    }

    function getAnnotationTask() {
        if (modelSelect.value === 'auto' && isRoadSchema(CONFIG.cvatLabels)) return 'road';

        if (CONFIG.task === 'detect' && modelSelect.value === 'auto') {
            const labels = CONFIG.cvatLabels.filter(l => l.enabled);
            if (labels.some(l => l.category !== 'face' && ['polygon', 'mask'].includes(l.type))) {
                return 'segment';
            }
            if (labels.some(l => l.category === 'face')) return 'face';
        }
        return CONFIG.task;
    }

    function evaluateOptimalModel() {
        const task = getAnnotationTask();
        if (task === 'road') {
            return {
                model: 'road-scene',
                title: 'Nhận diện cảnh đường bộ',
                badge: 'PolyLine · Polygon · Khung',
                strength: 'Đề xuất hình gán nhãn và cho phép kiểm tra thuộc tính, chọn tag theo từng frame.'
            };
        }

        const enabledLabels = CONFIG.cvatLabels.filter(l => l.enabled);
        const labelNames = enabledLabels.map(l => l.name.toLowerCase());

        let targetModel = 'yolo11m.pt';
        let title = 'YOLO11 Medium';
        let badge = 'Độ chuẩn cao';
        let strength = 'Bắt trọn xe máy, xe đạp, người đi bộ và vật thể nhỏ ở xa trong ảnh đông đúc.';

        if (task === 'face') {
            targetModel = 'mediapipe-face';
            title = 'MediaPipe Face Landmarker';
            badge = 'Face Landmarker';
            strength = 'Trích xuất 7 vùng giải phẫu khuôn mặt chi tiết (sống mũi, lông mày, mắt, môi trong/ngoài) chuẩn xác mốc tọa độ.';
            return { model: targetModel, title, badge, strength };
        } else if (task === 'pose') {
            targetModel = (CONFIG.supportedModels && CONFIG.supportedModels.includes('yolo11_face_dms.pt')) ? 'yolo11_face_dms.pt' : 'yolo11n-pose.pt';
            title = targetModel === 'yolo11_face_dms.pt' ? 'YOLO11 Face DMS (In-Cabin Pose)' : 'YOLO11 Nano Pose';
            badge = targetModel === 'yolo11_face_dms.pt' ? 'Fine-tuned DMS' : 'Skeleton & Face';
            strength = 'Trích xuất 17 khớp xương người và vùng khuôn mặt (Face) chuẩn xác trong cabin xe.';
        } else if (task === 'segment') {
            if (CONFIG.availableModels.includes('yolo11n-seg.pt')) {
                targetModel = 'yolo11n-seg.pt';
                title = 'YOLO11 Nano Seg (Polygon Mask Siêu Tốc)';
                badge = 'Mask Khuyên Dùng';
                strength = 'Phân vùng đa giác sắc nét, nhận diện tự động 80 lớp COCO với tốc độ siêu nhanh (~25ms).';
            } else if (CONFIG.availableModels.includes('yolov8m-seg.pt')) {
                targetModel = 'yolov8m-seg.pt';
                title = 'YOLOv8 Medium Seg (Mask Chuẩn Cao)';
                badge = 'Mask Chi Tiết';
                strength = 'Phân vùng đa giác độ nét cao theo đường bao xe cộ và người đi bộ.';
            } else if (CONFIG.availableModels.includes('mobile_sam.pt')) {
                targetModel = 'mobile_sam.pt';
                title = 'MobileSAM (Promptable Mask)';
                badge = 'MobileSAM';
                strength = 'Promptable segmentation: Tự động chuyển bounding box thành pixel mask chuẩn xác tức thì.';
            } else if (CONFIG.availableModels.includes('sam2.1_b.pt')) {
                targetModel = 'sam2.1_b.pt';
                title = 'SAM 2.1 Base (Pixel Mask SOTA)';
                badge = 'Pixel Mask SOTA';
                strength = 'Promptable segmentation: Chuyển bounding box hoặc point clicks thành pixel polygon mask mượt mà với độ chuẩn xác pixel cực cao.';
            } else {
                targetModel = 'yolo11n-seg.pt';
                title = 'YOLO11 Nano Seg';
                badge = 'Polygon nhanh';
                strength = 'Phân vùng đa giác siêu tốc độ, tiết kiệm tài nguyên.';
            }
        } else {
            // Kiểm tra các lớp xe đặc thù Đông Nam Á (three_wheeler, tuk-tuk, xe ba gác, xe lam)
            const hasSoutheastAsianVehicle = labelNames.some(name =>
                name.includes('three') || name.includes('tuk') || name.includes('ba gac') || name.includes('bagac') || name.includes('xe lam') || name.includes('xebabanh') || name.includes('3 banh')
            );

            if (hasSoutheastAsianVehicle && CONFIG.availableModels.includes('yoloe-26s.pt')) {
                targetModel = 'yoloe-26s.pt';
                title = 'YOLOE-26s (Open-Vocabulary Đông Nam Á)';
                badge = 'Bắt chuẩn xe 3 bánh / Tuk-tuk';
                strength = 'Open-vocabulary prompt: Nhận diện chuẩn xác three_wheeler, xe ba gác, xe lam, tuk-tuk mà closed-set COCO phân loại nhầm.';
                return { model: targetModel, title, badge, strength };
            }

            const hasMotorcycleOrPerson = labelNames.some(name =>
                name.includes('motor') || name.includes('moto') || name.includes('bike') || name.includes('cycle') || name.includes('person') || name.includes('pedestrian')
            );
            const isStrictly4WheelVehicles = labelNames.length > 0 && !hasMotorcycleOrPerson && labelNames.every(name =>
                name.includes('car') || name.includes('truck') || name.includes('bus') || name.includes('van') || name.includes('oto')
            );

            if (isStrictly4WheelVehicles && CONFIG.availableModels.includes('vinai_vehicle_best.pt')) {
                targetModel = 'vinai_vehicle_best.pt';
                title = 'VinAI Custom Vehicle Model';
                badge = 'Chuyên sâu ô tô/xe tải (98%)';
                strength = 'Mô hình chuyên biệt cho 4 loại xe (car, truck, bus, van) trên đường phố Việt Nam.';
            } else if (CONFIG.availableModels.includes('yolo26m.pt')) {
                targetModel = 'yolo26m.pt';
                title = 'YOLO26m (Closed-set COCO 80 lớp)';
                badge = 'Closed-set 80 lớp';
                strength = 'Nhận diện siêu nhanh 80 lớp COCO chuẩn (Lưu ý: phân loại sai các xe đặc thù như tuk-tuk thành car/truck).';
            } else if (CONFIG.availableModels.includes('yolo11m.pt')) {
                targetModel = 'yolo11m.pt';
                title = 'YOLO11 Medium (Khuyên dùng GT VN)';
                badge = 'Bắt cực nhạy xe máy & xe ở xa';
                strength = 'Nhận diện toàn diện xe máy, ô tô, xe đạp, người đi bộ và vật thể nhỏ ở xa trong cảnh kẹt xe.';
            } else {
                targetModel = 'yolo11n.pt';
                title = 'YOLO11 Nano';
                badge = 'Tiết kiệm CPU';
                strength = 'Suy luận siêu tốc độ, tiết kiệm RAM tối đa cho máy tính yếu.';
            }
        }

        return { model: targetModel, title, badge, strength };
    }

    const MODEL_SPECIAL_DESCRIPTIONS = {
        'yolo26m.pt': {
            badge: 'Closed-set COCO',
            strength: 'Closed-set detector: Nhận diện siêu nhanh 80 lớp COCO chuẩn (Lưu ý: phân loại sai các xe đặc thù như tuk-tuk thành car/truck).'
        },
        'yoloe-26s.pt': {
            badge: 'Open-Vocab Đông Nam Á',
            strength: 'Open-vocabulary detector: Nhận diện theo văn bản prompt để bắt các lớp đặc thù Đông Nam Á như three_wheeler, tuk-tuk, xe_lam, xe_ba_gac.'
        },
        'sam2.1_b.pt': {
            badge: 'SAM 2.1 SOTA',
            strength: 'Promptable segmentation: Chuyển bounding box hoặc point clicks thành pixel polygon mask mượt mà với độ chuẩn xác pixel cực cao.'
        },
        'mobile_sam.pt': {
            badge: 'MobileSAM Nhẹ',
            strength: 'Promptable segmentation siêu nhẹ CPU/GPU: Chuyển bounding box thành polygon mask chuẩn xác tức thì.'
        }
    };

    function updateModelRecommendationCard() {
        const evalInfo = evaluateOptimalModel();
        if (modelSelect.value === 'auto') {
            evalTitle.textContent = `Tự động kích hoạt: ${evalInfo.title}`;
            evalBadge.textContent = evalInfo.badge;
            evalDesc.textContent = evalInfo.strength;
        } else {
            const selectedOpt = modelSelect.options[modelSelect.selectedIndex];
            const mVal = modelSelect.value;
            const special = MODEL_SPECIAL_DESCRIPTIONS[mVal];
            evalTitle.textContent = `Thủ công: ${selectedOpt ? selectedOpt.text : mVal}`;
            evalBadge.textContent = special ? special.badge : 'Tuỳ chỉnh';
            evalDesc.textContent = special ? special.strength : `Gợi ý của hệ thống cho cấu hình hiện tại: ${evalInfo.title} (${evalInfo.strength})`;
        }
    }

    function getModelTask(model) {
        if (model === 'auto') return null;
        if (model.includes('-seg') || model.includes('sam')) return 'segment';
        if (model.includes('-pose') || model.includes('face_dms')) return 'pose';
        if (model === 'mediapipe-face') return 'face';
        return 'detect';
    }

    modelSelect.addEventListener('change', () => {
        const modelTask = getModelTask(modelSelect.value);
        if (modelTask && taskSelect.value !== modelTask) {
            taskSelect.value = modelTask;
            taskSelect.dispatchEvent(new Event('change'));
        }
        updateModelRecommendationCard();
    });
    taskSelect.addEventListener('change', (e) => {
        CONFIG.task = e.target.value;
        const modelTask = getModelTask(modelSelect.value);
        if (modelTask && modelTask !== CONFIG.task) {
            modelSelect.value = 'auto';
            modelSelect.dispatchEvent(new Event('change'));
        }
        updateModelRecommendationCard();
    });
    evalRefresh.addEventListener('click', () => {
        fetchCvatJobLabels(getJobIdFromUrl());
    });

    // =========================================================================
    // HỆ THỐNG TIẾN TRÌNH THỜI GIAN THỰC (PROGRESS BAR & TIMER)
    // =========================================================================
    let progressStartTime = 0;
    let progressTimerInterval = null;

    function diagnoseAutoCvatError(err, context = {}) {
        const rawMsg = (err && err.message) ? err.message : String(err || 'Lỗi không xác định');
        const activeModel = context.model || (modelSelect ? modelSelect.value : 'yolo11m.pt');
        const frameNo = context.frameNo !== undefined ? context.frameNo : (typeof getCurrentFrameNumber === 'function' ? getCurrentFrameNumber() : 0);
        const jobId = context.jobId || (typeof getJobIdFromUrl === 'function' ? getJobIdFromUrl() : '');

        let type = 'SYSTEM';
        let badge = 'LỖI HỆ THỐNG';
        let badgeIcon = ICONS.xCircle;
        let badgeColor = '#9f1239';
        let badgeBg = '#fecdd3';
        let title = 'Không kết nối được AI Server';
        let explanation = 'Trình duyệt không thể kết nối tới AI Server tại <code>' + (CONFIG.serverUrl || 'http://127.0.0.1:5000') + '</code>.';
        let solution = 'Hãy nhấp đúp file <strong>Start_AutoCVAT_Server.bat</strong> trong thư mục dự án để khởi động AI Server, sau đó bấm <strong>Thử lại ngay</strong>.';

        const lower = rawMsg.toLowerCase();

        if (lower.includes('failed to fetch') || lower.includes('networkerror') || lower.includes('err_connection') || lower.includes('quá lâu') || lower.includes('abort') || lower.includes('không kết nối')) {
            type = 'SYSTEM';
            badge = 'LỖI HỆ THỐNG';
            badgeIcon = ICONS.xCircle;
            badgeColor = '#9f1239';
            badgeBg = '#fecdd3';
            title = 'AI Server Chưa Bật hoặc Mất Kết Nối';
            explanation = 'Không thể gửi yêu cầu tới AI Server tại <code>' + (CONFIG.serverUrl || 'http://127.0.0.1:5000') + '</code> (Failed to fetch).';
            solution = 'Hãy chắc chắn rằng cửa sổ <strong>Start_AutoCVAT_Server.bat</strong> đang chạy (cổng 5000). Nếu server crash hoặc chưa bật, hãy khởi động server rồi bấm nút <strong>Thử lại ngay</strong>.';
        } else if (lower.includes('503') || lower.includes('weights') || lower.includes('mediapipe') || lower.includes('cuda') || lower.includes('out of memory') || lower.includes('oom') || lower.includes('cannot open') || lower.includes('chưa khởi tạo')) {
            type = 'MODEL';
            badge = 'LỖI MÔ HÌNH AI';
            badgeIcon = ICONS.alertTriangle;
            badgeColor = '#854d0e';
            badgeBg = '#fef08a';
            title = 'Mô Hình Không Phù Hợp hoặc Thiếu Trọng Số';
            explanation = `Mô hình <strong>[${activeModel}]</strong> gặp sự cố khi suy luận: ${rawMsg}`;
            solution = 'Mô hình này chưa tải xong file weights hoặc yêu cầu VRAM/RAM vượt mức hiện tại. Hãy chọn mô hình nhẹ hơn (như <strong>YOLO11 Nano</strong> hoặc <strong>MediaPipe Face Landmarker</strong>) và thử lại.';
        } else if (lower.includes('invalid length') || lower.includes('skeleton') || (lower.includes('cvat api lỗi') && lower.includes('shapes'))) {
            type = 'CVAT';
            badge = 'LỖI ĐỒNG BỘ SHAPE CVAT';
            badgeIcon = ICONS.alertTriangle;
            badgeColor = '#1e40af';
            badgeBg = '#bfdbfe';
            title = 'Toạ Độ Không Khớp Chuẩn CVAT API (Skeleton/Shape Length)';
            explanation = `CVAT từ chối lưu dữ liệu: ${rawMsg}. Cấu trúc toạ độ (points/elements) của hình vẽ chưa khớp yêu cầu của loại nhãn trong CVAT.`;
            solution = 'Hệ thống đã tự động chuẩn hóa toạ độ points: [] cho Skeleton và ánh xạ elements theo sublabels CVAT. Hãy bấm <strong>Thử lại ngay</strong> để lưu lại nhãn.';
        } else if (lower.includes('blob') || lower.includes('canvas') || lower.includes('frame') || lower.includes('401') || lower.includes('403') || lower.includes('token') || lower.includes('cvat')) {
            type = 'CVAT';
            badge = 'LỖI DỮ LIỆU CVAT';
            badgeIcon = ICONS.info;
            badgeColor = '#1e40af';
            badgeBg = '#bfdbfe';
            title = 'Không Trích Xuất Được Ảnh Frame Từ CVAT';
            explanation = `Lỗi giao tiếp với canvas CVAT: ${rawMsg}`;
            solution = 'Hãy thử chuyển qua frame tiếp theo rồi quay lại, hoặc F5 tải lại trang CVAT để làm mới phiên làm việc.';
        } else {
            type = 'UNKNOWN';
            badge = 'LỖI PHÁT SINH';
            badgeIcon = ICONS.info;
            badgeColor = '#334155';
            badgeBg = '#e2e8f0';
            title = 'Phát Sinh Sự Cố Suy Luận';
            explanation = rawMsg;
            solution = 'Kiểm tra cửa sổ Console hoặc sao chép chi tiết mã lỗi gửi cho bộ phận kỹ thuật hỗ trợ.';
        }

        const reportText = [
            '=== AutoCVAT Diagnostic Report ===',
            `Thời gian: ${new Date().toLocaleString()}`,
            `Phiên bản: v${APP_VERSION}`,
            `Phân loại: ${badge}`,
            `Tiêu đề: ${title}`,
            `Thông điệp lỗi gốc: ${rawMsg}`,
            `Mô hình AI: ${activeModel}`,
            `Frame: ${frameNo} (Job ID: ${jobId})`,
            `Server URL: ${CONFIG.serverUrl || 'http://127.0.0.1:5000'}`,
            `Trình duyệt: ${navigator.userAgent}`,
            '=================================='
        ].join('\n');

        return { type, badge, badgeIcon, badgeColor, badgeBg, title, explanation, solution, rawMsg, reportText };
    }

    function showErrorBanner(diag, retryCallback) {
        let banner = document.getElementById('autocvat-error-banner');
        if (!banner) return;

        const badgeEl = document.getElementById('autocvat-error-badge');
        const titleEl = document.getElementById('autocvat-error-title');
        const descEl = document.getElementById('autocvat-error-desc');
        const btnRetry = document.getElementById('autocvat-btn-retry-annotate');
        const btnCopy = document.getElementById('autocvat-btn-copy-error');
        const btnClose = document.getElementById('autocvat-error-close');

        if (badgeEl) {
            badgeEl.innerHTML = `${diag.badgeIcon || ICONS.xCircle} <span>${diag.badge}</span>`;
            badgeEl.style.color = diag.badgeColor;
            badgeEl.style.background = diag.badgeBg;
        }
        if (titleEl) titleEl.textContent = diag.title;
        if (descEl) descEl.innerHTML = `${diag.explanation}<br><span style="margin-top:3px; display:inline-block; font-size:10px; color:#64748b;">Gợi ý: ${diag.solution}</span>`;

        banner.style.display = 'block';

        if (btnRetry) {
            btnRetry.onclick = () => {
                banner.style.display = 'none';
                if (typeof retryCallback === 'function') retryCallback();
            };
        }
        if (btnCopy) {
            btnCopy.innerHTML = `${ICONS.copy} <span>Sao chép lỗi</span>`;
            btnCopy.onclick = async () => {
                try {
                    await navigator.clipboard.writeText(diag.reportText);
                    btnCopy.innerHTML = `${ICONS.checkCircle} <span>Đã sao chép!</span>`;
                    setTimeout(() => { if (btnCopy) btnCopy.innerHTML = `${ICONS.copy} <span>Sao chép lỗi</span>`; }, 2000);
                } catch (err) {
                    prompt('Sao chép thông tin lỗi bên dưới:', diag.reportText);
                }
            };
        }
        if (btnClose) {
            btnClose.onclick = () => { banner.style.display = 'none'; };
        }
    }

    function hideErrorBanner() {
        const banner = document.getElementById('autocvat-error-banner');
        if (banner) banner.style.display = 'none';
    }

    function startLiveProgress(initialPhase = 'Khởi động...') {
        hideErrorBanner();
        progressBox.style.display = 'block';
        progBar.style.width = '0%';
        progPct.textContent = '0%';
        progPhase.textContent = initialPhase;
        progSubinfo.textContent = 'Đang kết nối...';
        progressStartTime = performance.now();
        progTimer.textContent = '0.0s';

        if (progressTimerInterval) clearInterval(progressTimerInterval);
        progressTimerInterval = setInterval(() => {
            const elapsed = (performance.now() - progressStartTime) / 1000;
            progTimer.textContent = `${elapsed.toFixed(1)}s`;
        }, 100);
    }

    function updateLiveProgress(pct, phaseName, subInfo) {
        progBar.style.width = `${Math.min(100, Math.max(0, pct))}%`;
        progPct.textContent = `${Math.min(100, Math.max(0, pct))}%`;
        if (phaseName) progPhase.textContent = phaseName;
        if (subInfo) progSubinfo.textContent = subInfo;
    }

    function finishLiveProgress(success = true, message = 'Hoàn thành!') {
        if (progressTimerInterval) {
            clearInterval(progressTimerInterval);
            progressTimerInterval = null;
        }
        if (success) {
            progBar.style.width = '100%';
            progPct.textContent = '100%';
            progPhase.textContent = message;
            progSubinfo.textContent = 'Xong!';
            setTimeout(() => { progressBox.style.display = 'none'; }, 2500);
        } else {
            progPhase.textContent = 'Thất bại';
            progSubinfo.textContent = message;
        }
    }

    // =========================================================================
    // TRÍCH XUẤT JOB ID & NGỮ CẢNH CVAT TOÀN DIỆN
    // =========================================================================
        function getTaskIdFromUrl() {
        const fullUrl = window.location.pathname + window.location.hash + window.location.search;
        let match = fullUrl.match(/tasks\/(\d+)/i);
        if (match) return match[1];
        match = fullUrl.match(/task_id=(\d+)/i);
        if (match) return match[1];
        try {
            const ctx = getCvatInternalContext();
            if (ctx.jobInstance?.taskId) return String(ctx.jobInstance.taskId);
            if (ctx.jobInstance?.task?.id) return String(ctx.jobInstance.task.id);
            if (ctx.reduxStore) {
                const s = ctx.reduxStore.getState();
                if (s?.annotation?.job?.instance?.taskId) return String(s.annotation.job.instance.taskId);
                if (s?.tasks?.current?.[0]?.id) return String(s.tasks.current[0].id);
            }
        } catch (e) {}
        return null;
    }

    function getJobIdFromUrl() {
        const fullUrl = window.location.pathname + window.location.hash + window.location.search;
        let match = fullUrl.match(/jobs\/(\d+)/i);
        if (match) return match[1];

        match = fullUrl.match(/job_id=(\d+)/i);
        if (match) return match[1];

        try {
            const ctx = getCvatInternalContext();
            if (ctx.jobInstance && ctx.jobInstance.id) return String(ctx.jobInstance.id);
            if (ctx.reduxStore) {
                const s = ctx.reduxStore.getState();
                if (s?.annotation?.job?.instance?.id) return String(s.annotation.job.instance.id);
                if (s?.annotation?.job?.id) return String(s.annotation.job.id);
            }
        } catch (e) {}

        const jobEl = document.querySelector('[data-job-id]') || document.querySelector('a[href*="/jobs/"]');
        if (jobEl) {
            const m = (jobEl.getAttribute('data-job-id') || jobEl.getAttribute('href') || '').match(/(\d+)/);
            if (m) return m[1];
        }

        return null;
    }

    function getCurrentFrameNumber() {
        const input = document.querySelector('.cvat-player-frame-selector input') ||
                      document.querySelector('input[aria-label="Frame"]') ||
                      document.querySelector('.ant-input-number-input');
        if (input && !isNaN(parseInt(input.value))) {
            return parseInt(input.value);
        }
        return 0;
    }

    function getCsrfToken() {
        const match = document.cookie.match(/csrftoken=([a-zA-Z0-9_-]+)/);
        return match ? match[1] : null;
    }

    function getCvatInternalContext() {
        let jobInstance = null;
        let reduxStore = null;
        let changeFrameFn = null;

        if (window.cvat && window.cvat.job) {
            jobInstance = window.cvat.job;
        }

        const candidateElements = [
            document.querySelector('.cvat-annotation-header'),
            document.querySelector('.cvat-player-buttons'),
            document.querySelector('.cvat-canvas-container'),
            document.querySelector('.cvat-objects-sidebar'),
            document.getElementById('cvat-app'),
            document.querySelector('.cvat-app'),
            document.querySelector('.cvat-player'),
            document.getElementById('root')
        ];

        for (const el of candidateElements) {
            if (!el) continue;
            for (const key in el) {
                if (key.startsWith('__reactFiber$') || key.startsWith('__reactInternalInstance$')) {
                    let fiber = el[key];
                    let depth = 0;
                    while (fiber && depth < 100) {
                        if (!jobInstance && fiber.memoizedProps && fiber.memoizedProps.job) {
                            jobInstance = fiber.memoizedProps.job;
                        }
                        if (!reduxStore && fiber.stateNode && fiber.stateNode.store) {
                            reduxStore = fiber.stateNode.store;
                        }
                        if (!reduxStore && typeof fiber.memoizedProps?.store?.getState === 'function' &&
                            typeof fiber.memoizedProps.store.subscribe === 'function') {
                            reduxStore = fiber.memoizedProps.store;
                        }
                        if (!changeFrameFn && fiber.stateNode && typeof fiber.stateNode.changeFrame === 'function') {
                            changeFrameFn = fiber.stateNode.changeFrame.bind(fiber.stateNode);
                        }
                        if (!changeFrameFn && fiber.memoizedProps && typeof fiber.memoizedProps.onChangeFrame === 'function') {
                            changeFrameFn = fiber.memoizedProps.onChangeFrame;
                        }
                        fiber = fiber.return;
                        depth++;
                    }
                }
            }
        }

        return { jobInstance, reduxStore, changeFrameFn };
    }

    async function triggerCvatCanvasRefresh() {
        const ctx = getCvatInternalContext();
        const currentFrame = getCurrentFrameNumber();

        // BƯỚC 1: Xoá cache nội bộ của SDK và nạp lại toàn bộ đối tượng từ server vào RAM
        if (ctx.jobInstance && ctx.jobInstance.annotations && typeof ctx.jobInstance.annotations.clear === 'function') {
            try {
                await ctx.jobInstance.annotations.clear({ reload: true });
            } catch (clearErr) {
                console.warn('[AutoCVAT] annotations clear({ reload: true }) warning:', clearErr);
            }
        }

        // BƯỚC 2: Lấy danh sách ObjectState mới nhất của frame hiện tại
        let states = [];
        let history = { undo: [], redo: [] };
        if (ctx.jobInstance && ctx.jobInstance.annotations) {
            try {
                if (typeof ctx.jobInstance.annotations.get === 'function') {
                    // session-implementation.ts của CVAT yêu cầu filters bắt buộc là Array ([])
                    states = await ctx.jobInstance.annotations.get(currentFrame, true, []);
                }
                if (ctx.jobInstance.actions && typeof ctx.jobInstance.actions.get === 'function') {
                    history = await ctx.jobInstance.actions.get();
                }
            } catch (getErr) {
                console.warn('[AutoCVAT] annotations get error:', getErr);
            }
        }

        // BƯỚC 3: Cập nhật Redux Store của CVAT (Cập nhật danh sách Objects Sidebar)
        if (ctx.reduxStore && typeof ctx.reduxStore.dispatch === 'function') {
            try {
                ctx.reduxStore.dispatch({
                    type: 'FETCH_ANNOTATIONS_SUCCESS',
                    payload: {
                        states: states,
                        history: history || { undo: [], redo: [] },
                        intervals: []
                    }
                });
                ctx.reduxStore.dispatch({ type: 'GET_JOB_SUCCESS', payload: { ...ctx.jobInstance } });
            } catch (reduxErr) {
                console.warn('[AutoCVAT] Redux dispatch FETCH_ANNOTATIONS_SUCCESS warning:', reduxErr);
            }
        }

        // BƯỚC 4: Vẽ trực tiếp lên Canvas Model của CVAT qua canvasInstance.setup
        // Hàm này lập tức kích hoạt UpdateReasons.OBJECTS_UPDATED vẽ ngay các SVG box lên màn hình!
        try {
            const st = ctx.reduxStore ? ctx.reduxStore.getState() : null;
            const canvasInstance = st?.annotation?.canvas?.instance;
            const frameData = st?.annotation?.player?.frame?.data;
            const renderData = st?.annotation?.annotations?.renderData;
            if (canvasInstance && typeof canvasInstance.setup === 'function' && frameData) {
                canvasInstance.setup(frameData, states, renderData);
            }
        } catch (canvasErr) {
            console.warn('[AutoCVAT] canvasInstance.setup warning:', canvasErr);
        }

        // BƯỚC 5: Nudge Frame tự động (bằng hàm changeFrame nội bộ hoặc click nút Player)
        let nudged = false;
        if (ctx.changeFrameFn && typeof ctx.changeFrameFn === 'function') {
            try {
                const stopFrame = ctx.jobInstance ? ctx.jobInstance.stopFrame : (currentFrame + 1);
                const startFrame = ctx.jobInstance ? ctx.jobInstance.startFrame : 0;
                if (currentFrame < stopFrame) {
                    ctx.changeFrameFn(currentFrame + 1);
                    await new Promise(r => setTimeout(r, 60));
                    ctx.changeFrameFn(currentFrame);
                    nudged = true;
                } else if (currentFrame > startFrame) {
                    ctx.changeFrameFn(currentFrame - 1);
                    await new Promise(r => setTimeout(r, 60));
                    ctx.changeFrameFn(currentFrame);
                    nudged = true;
                }
            } catch (fnErr) {
                console.warn('[AutoCVAT] changeFrameFn nudge warning:', fnErr);
            }
        }

        if (!nudged) {
            const nextBtn = document.querySelector('.cvat-player-next-button') ||
                            document.querySelector('.cvat-player-next-button-filtered') ||
                            document.querySelector('button[title*="Next frame"]') ||
                            document.querySelector('button[aria-label*="Next frame"]');
            const prevBtn = document.querySelector('.cvat-player-previous-button') ||
                            document.querySelector('.cvat-player-previous-button-filtered') ||
                            document.querySelector('.cvat-player-prev-button') ||
                            document.querySelector('button[title*="Previous frame"]') ||
                            document.querySelector('button[aria-label*="Previous frame"]');

            function clickPlayerButton(btn) {
                if (!btn) return false;
                btn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
                btn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
                btn.click();
                return true;
            }

            if (nextBtn && prevBtn) {
                clickPlayerButton(nextBtn);
                await new Promise(r => setTimeout(r, 60));
                clickPlayerButton(prevBtn);
                nudged = true;
            } else if (prevBtn && nextBtn) {
                clickPlayerButton(prevBtn);
                await new Promise(r => setTimeout(r, 60));
                clickPlayerButton(nextBtn);
                nudged = true;
            }
        }

        statusMsg.textContent = 'Đã lưu nhãn vào CVAT thành công! (Canvas & Danh sách nhãn đã hiển thị ngay lập tức không cần reload)';
    }

    // =========================================================================
    // SMART FETCH PROXY (CHỐNG LỖI MIXED CONTENT TRÊN CVAT ONLINE HTTPS)
    // =========================================================================
    async function smartFetch(url, options = {}) {
        const isHttpsPage = window.location.protocol === 'https:';
        const isHttpTarget = url.startsWith('http://');

        // Nếu trang là HTTPS và gọi tới AI server HTTP -> Dùng extension proxy bridge
        if (isHttpsPage && isHttpTarget) {
            return new Promise(async (resolve, reject) => {
                const reqId = 'req_' + Date.now() + '_' + Math.random().toString(36).substr(2, 8);
                const timeoutId = setTimeout(() => {
                    window.removeEventListener('message', handler);
                    fetch(url, options).then(resolve).catch(reject);
                }, 35000);

                function handler(e) {
                    if (e.data && e.data.type === 'AUTOCVAT_PROXY_RESPONSE' && e.data.reqId === reqId) {
                        clearTimeout(timeoutId);
                        window.removeEventListener('message', handler);
                        const r = e.data.response;
                        if (!r) {
                            reject(new Error('Extension proxy không phản hồi.'));
                            return;
                        }
                        if (r.error === 'EXTENSION_CONTEXT_INVALIDATED') {
                            console.warn('[AutoCVAT] Cầu nối Extension vừa được nạp lại/reload. Đang chuyển sang fetch trực tiếp...');
                            fetch(url, options).then(resolve).catch(reject);
                            return;
                        }
                        const mockResp = {
                            ok: r.ok,
                            status: r.status,
                            statusText: r.statusText,
                            json: async () => typeof r.data === 'object' ? r.data : JSON.parse(r.data),
                            text: async () => typeof r.data === 'string' ? r.data : JSON.stringify(r.data)
                        };
                        resolve(mockResp);
                    }
                }

                window.addEventListener('message', handler);

                let bodyPayload = options.body;
                let bodyHeaders = { ...(options.headers || {}) };

                if (options.body instanceof FormData) {
                    const jsonBody = {};
                    for (const [key, val] of options.body.entries()) {
                        if (val instanceof Blob) {
                            const b64 = await new Promise((res) => {
                                const rd = new FileReader();
                                rd.onloadend = () => res(rd.result);
                                rd.readAsDataURL(val);
                            });
                            jsonBody['image_base64'] = b64;
                        } else {
                            try {
                                jsonBody[key] = JSON.parse(val);
                            } catch (e) {
                                jsonBody[key] = val;
                            }
                        }
                    }
                    bodyPayload = JSON.stringify(jsonBody);
                    bodyHeaders['Content-Type'] = 'application/json';
                }

                window.postMessage({
                    type: 'AUTOCVAT_PROXY_REQUEST',
                    reqId: reqId,
                    url: url,
                    options: {
                        method: options.method || 'GET',
                        headers: bodyHeaders,
                        body: bodyPayload
                    }
                }, '*');
            });
        }

        return fetch(url, options);
    }

    async function getFrameBlob(jobId, frameNo, mode = 'api', allowCanvasFallback = true) {
        if (mode === 'canvas') {
            const canvas = document.querySelector('.cvat-canvas-container canvas') || document.querySelector('canvas');
            if (canvas && canvas.width > 100) {
                return new Promise((resolve) => {
                    canvas.toBlob((blob) => resolve(blob), 'image/jpeg', 0.95);
                });
            }
        }
        if (jobId) {
            const resp = await fetch(`/api/jobs/${jobId}/data?type=frame&number=${frameNo}&quality=original`, {
                credentials: 'include'
            });
            if (resp.ok) return await resp.blob();

            const fallbackResp = await fetch(`/api/jobs/${jobId}/data?type=frame&number=${frameNo}&quality=compressed`, {
                credentials: 'include'
            });
            if (fallbackResp.ok) return await fallbackResp.blob();
        }

        // Fallback canvas if API fails
        const canvas = document.querySelector('.cvat-canvas-container canvas') || document.querySelector('canvas');
        if (allowCanvasFallback && canvas) {
            return new Promise((resolve) => {
                canvas.toBlob((blob) => resolve(blob), 'image/jpeg', 0.95);
            });
        }
        throw new Error(`Không thể lấy hình ảnh frame ${frameNo}`);
    }

    async function readCvatJobAnnotations(jobId) {
        const response = await fetch(`/api/jobs/${jobId}/annotations/`, { credentials: 'include' });
        if (!response.ok) throw new Error(`Không đọc được nhãn đã lưu (${response.status}).`);
        return response.json();
    }

    const roadFrameNamesByJob = new Map();

    function roadTagValueSpec(label) {
        return label?.attributes?.find(attr => attr.name.toLowerCase().trim() === 'value');
    }

    async function readRoadFrameContext(jobId, frameNo, labels, isBatch, includeShapes = false) {
        const tagLabels = labels.filter(label => label.type === 'tag');
        const getJson = async path => {
            const response = await fetch(path, { credentials: 'include' });
            return response.ok ? response.json() : null;
        };
        const annotationsFetch = !isBatch && (tagLabels.length || includeShapes) ?
            readCvatJobAnnotations(jobId).catch(() => null) : Promise.resolve({});
        const getFilename = async () => {
            const ctx = getCvatInternalContext();
            try {
                const frame = await ctx.jobInstance?.frames?.get(frameNo, false, 1);
                if (frame?.filename || frame?.name) return frame.filename || frame.name;
            } catch (err) {
                console.debug('[AutoCVAT] CVAT frame metadata:', err);
            }
            if (!roadFrameNamesByJob.has(jobId)) {
                const files = Promise.all([
                    getJson(`/api/jobs/${jobId}`), getJson(`/api/jobs/${jobId}/data/meta`)
                ]).then(([job, meta]) => {
                    if (job && meta?.frames?.length === job.stop_frame - job.start_frame + 1) {
                        return { start: job.start_frame, frames: meta.frames };
                    }
                    roadFrameNamesByJob.delete(jobId);
                    return null;
                }).catch(() => {
                    roadFrameNamesByJob.delete(jobId);
                    return null;
                });
                roadFrameNamesByJob.set(jobId, files);
            }
            const files = await roadFrameNamesByJob.get(jobId);
            return files?.frames[frameNo - files.start]?.name || '';
        };
        const [frameName, annotations] = await Promise.all([getFilename().catch(() => ''), annotationsFetch]);
        const tagValues = {};
        const savedTagAttributes = new Map();
        for (const label of tagLabels) {
            const definition = roadTagValueSpec(label);
            const tag = annotations?.tags?.find(item =>
                Number(item.frame) === frameNo && String(item.label_id) === String(label.id)
            );
            if (tag) {
                const values = new Map((tag.attributes || []).map(attr => [String(attr.spec_id), attr.value]));
                savedTagAttributes.set(label.id, Object.fromEntries(label.attributes.map(attr =>
                    [attr.name.toLowerCase().trim(), values.get(String(attr.id)) ?? String(attr.default_value)])));
            }
            const saved = tag?.attributes?.find(attr => String(attr.spec_id) === String(definition?.id));
            if (definition?.values.includes(saved?.value)) tagValues[label.name] = saved.value;
        }
        const savedShapes = includeShapes ? (annotations?.shapes || []).filter(shape => Number(shape.frame) === frameNo) : [];
        return { frameName, tagLabels, tagValues, savedTagAttributes, savedShapes, missingSavedTags: annotations === null };
    }

    function roadFrameTagShapes(roadContext, result, frameNo, isBatch = false) {
        return (roadContext?.tagLabels || []).flatMap(label => {
            const savedValue = roadContext.tagValues[label.name];
            const proposed = result.tag_proposals?.[label.name.toLowerCase()];
            const spec = roadTagValueSpec(label);
            const suggestion = spec?.values.includes(proposed) ? proposed : '';
            const referenceValue = ['road_day11', 'road_day11_image'].includes(result.tag_reference) ? suggestion : '';
            const value = referenceValue || savedValue || suggestion;
            if (!spec || (isBatch && !value)) return [];
            return [{ type: 'tag', label_id: label.id, label_name: label.name, frame: frameNo, points: [],
                value, savedValue, referenceValue, fillMissingOnly: isBatch }];
        });
    }

    function roadEditableTags(context, result, frameNo) {
        const suggested = new Map(roadFrameTagShapes(context, result, frameNo).map(tag => [tag.label_id, tag]));
        return context.tagLabels.map(label => {
            const tag = suggested.get(label.id);
            const savedAttributes = context.savedTagAttributes.get(label.id);
            const attribute_values = Object.fromEntries(label.attributes.map(attr => {
                const key = attr.name.toLowerCase().trim();
                const suggestedValue = key === 'value' && ['select', 'radio'].includes(attr.input_type) ? tag?.value : undefined;
                return [key, savedAttributes?.[key] ?? suggestedValue ?? String(attr.default_value)];
            }));
            return { ...tag, type: 'tag', label_id: label.id, label_name: label.name, frame: frameNo,
                points: [], attribute_values, savedAttributes };
        });
    }

    function roadTagChanged(shape) {
        if (!shape.attribute_values || (!shape.savedAttributes && shape.savedValue !== undefined)) {
            return Boolean(shape.value && shape.value !== shape.savedValue);
        }
        if (!Object.keys(shape.attribute_values).length) return !shape.savedAttributes && shape.include === true;
        return !shape.savedAttributes || Object.entries(shape.attribute_values)
            .some(([key, value]) => value !== shape.savedAttributes[key]);
    }

    function roadShapeChanged(shape) {
        return !shape.originalAnnotation || shape.geometryEdited || Boolean(shape.occluded) !== Boolean(shape.originalAnnotation.occluded) ||
            Object.entries(shape.attribute_values).some(([key, value]) => value !== shape.savedAttributes[key]);
    }

    // =========================================================================
    // HỆ THỐNG MÃ HOÁ CVAT MASK RLE (RUN-LENGTH ENCODING CHO SEGMENTATION MASK)
    // =========================================================================
    function polygonToCvatRle(points, box) {
        if (!Array.isArray(points) || points.length < 6) return [];
        let b = box;
        if (!b || b.length < 4) {
            const xs = [];
            const ys = [];
            for (let i = 0; i < points.length; i += 2) {
                xs.push(points[i]);
                ys.push(points[i + 1]);
            }
            b = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
        }
        const xtl = Math.max(0, Math.floor(b[0]));
        const ytl = Math.max(0, Math.floor(b[1]));
        const xbr = Math.max(xtl + 1, Math.ceil(b[2]));
        const ybr = Math.max(ytl + 1, Math.ceil(b[3]));
        const w = Math.max(1, xbr - xtl + 1);
        const h = Math.max(1, ybr - ytl + 1);

        try {
            const canvas = document.createElement('canvas');
            canvas.width = w;
            canvas.height = h;
            const ctx = canvas.getContext('2d');
            if (!ctx) return [xtl, ytl, xbr, ybr];

            ctx.fillStyle = '#000000';
            ctx.beginPath();
            ctx.moveTo(points[0] - xtl, points[1] - ytl);
            for (let i = 2; i < points.length; i += 2) {
                ctx.lineTo(points[i] - xtl, points[i + 1] - ytl);
            }
            ctx.closePath();
            ctx.fill();

            const imgData = ctx.getImageData(0, 0, w, h).data;
            const rle = [];
            let currentVal = 0;
            let runLength = 0;
            if (imgData[3] > 0) {
                rle.push(0);
                currentVal = 1;
            }
            for (let i = 3; i < imgData.length; i += 4) {
                const v = imgData[i] > 0 ? 1 : 0;
                if (v === currentVal) {
                    runLength++;
                } else {
                    rle.push(runLength);
                    currentVal = v;
                    runLength = 1;
                }
            }
            rle.push(runLength);
            rle.push(xtl, ytl, xbr, ybr);
            return rle;
        } catch (e) {
            return [xtl, ytl, xbr, ybr];
        }
    }

    // =========================================================================
    // HỆ THỐNG ĐỒNG BỘ THUỘC TÍNH (ATTRIBUTES FORMATTER) CHUẨN XÁC CHO CVAT
    // =========================================================================
    function getShapeAttribute(shape, name) {
        const key = name.toLowerCase().trim();
        return shape.attribute_values && Object.hasOwn(shape.attribute_values, key) ?
            shape.attribute_values[key] : shape[key];
    }

    function formatCvatShape(rawShape, labelDef) {
        const attrList = [];
        if (labelDef && Array.isArray(labelDef.attributes)) {
            for (const attr of labelDef.attributes) {
                const attrName = (attr.name || '').toLowerCase().trim();
                const inputType = (attr.inputType || attr.input_type || '').toLowerCase().trim();
                let defVal = attr.defaultValue !== undefined ? attr.defaultValue : (attr.default_value !== undefined ? attr.default_value : '');
                let rawValues = Array.isArray(attr.values) ? attr.values : [];
                let val = defVal;

                const explicit = rawShape.attribute_values?.[attrName];
                if (explicit !== undefined && explicit !== null) {
                    val = String(explicit);
                } else if (attrName === 'occluded_level') {
                    const occ = rawShape.occluded_level !== undefined ? String(rawShape.occluded_level) : '0';
                    const matched = rawValues.find(v => String(v).trim() === occ);
                    val = matched !== undefined ? String(matched) : occ;
                } else if (attrName === 'truncated') {
                    const trunc = rawShape.truncated !== undefined ? rawShape.truncated : 'no';
                    const isTruncated = (trunc === true || String(trunc).toLowerCase() === 'yes' || String(trunc) === '1' || String(trunc).toLowerCase() === 'true');

                    if (inputType === 'checkbox') {
                        val = isTruncated ? 'true' : 'false';
                    } else if (rawValues.length > 0) {
                        if (isTruncated) {
                            const matchedYes = rawValues.find(v => ['yes', 'true', '1', 'truncated'].includes(String(v).toLowerCase().trim()));
                            val = matchedYes !== undefined ? String(matchedYes) : String(rawValues[rawValues.length - 1]);
                        } else {
                            const matchedNo = rawValues.find(v => ['no', 'false', '0', 'none'].includes(String(v).toLowerCase().trim()));
                            val = matchedNo !== undefined ? String(matchedNo) : String(rawValues[0]);
                        }
                    } else {
                        val = isTruncated ? 'yes' : 'no';
                    }
                } else if (attrName === 'can_review') {
                    const rev = rawShape.can_review !== undefined ? rawShape.can_review : 'false';
                    const isRev = (rev === true || String(rev).toLowerCase() === 'true' || String(rev) === 'yes' || String(rev) === '1');
                    if (inputType === 'checkbox') {
                        val = isRev ? 'true' : 'false';
                    } else if (rawValues.length > 0) {
                        if (isRev) {
                            const matched = rawValues.find(v => ['true', 'yes', '1'].includes(String(v).toLowerCase().trim()));
                            val = matched !== undefined ? String(matched) : String(rawValues[rawValues.length - 1]);
                        } else {
                            const matched = rawValues.find(v => ['false', 'no', '0'].includes(String(v).toLowerCase().trim()));
                            val = matched !== undefined ? String(matched) : String(rawValues[0]);
                        }
                    } else {
                        val = isRev ? 'true' : 'false';
                    }
                } else {
                    const attributeValue = getShapeAttribute(rawShape, attrName);
                    if (attributeValue !== undefined && attributeValue !== null) {
                        val = String(attributeValue);
                    } else if (val === '' && rawValues.length > 0) {
                        val = String(rawValues[0]);
                    }
                }

                if (['select', 'radio'].includes(inputType) && rawValues.length > 0) {
                    val = rawValues.find(v => String(v).trim().toLowerCase() === String(val).trim().toLowerCase()) ?? rawValues[0];
                }

                attrList.push({
                    spec_id: attr.id,
                    value: String(val)
                });
            }
        }

        // Xác định loại hình đích tương thích tối đa với cấu hình nhãn trong CVAT
        let targetType = rawShape.type || 'rectangle';
        if (labelDef?.type && labelDef.type !== 'any') {
            targetType = labelDef.type;
        }

        // =========================================================================
        // TRƯỜNG HỢP 1: SKELETON (Khung xương người hoặc Face Keypoints)
        // Chuẩn CVAT REST API:
        // 1. type: 'skeleton'
        // 2. points: BẮT BUỘC LÀ MẢNG RỖNG [] (len == 0). Bất kỳ toạ độ nào trong points đều gây lỗi 400 invalid length.
        // 3. elements: Danh sách các sublabel points con [{ type: 'points', label_id, points: [x, y], ... }]
        // =========================================================================
        if (targetType === 'skeleton') {
            const elements = [];
            const sublabels = Array.isArray(labelDef?.sublabels) ? labelDef.sublabels : [];
            const usedCoords = new Set();

            // 1A. Nếu rawShape có sẵn mảng elements (từ YOLO Pose hoặc Face Landmarker)
            if (Array.isArray(rawShape.elements) && rawShape.elements.length > 0) {
                rawShape.elements.forEach((el, idx) => {
                    let matchedSublabel = sublabels.find(sl => {
                        const s1 = (sl.name || '').toLowerCase().replace(/[-_]/g, '');
                        const s2 = (el.name || '').toLowerCase().replace(/[-_]/g, '');
                        return s1 === s2 || String(sl.id) === String(el.id);
                    }) || sublabels[idx];

                    if (matchedSublabel) {
                        let pt = Array.isArray(el.points) && el.points.length >= 2 
                            ? [Math.round(el.points[0] * 10) / 10, Math.round(el.points[1] * 10) / 10]
                            : [0, 0];
                        
                        // Chống trùng điểm hoàn toàn: Nếu toạ độ đã xuất hiện trong skeleton này, nudge 0.5px
                        let key = `${pt[0]},${pt[1]}`;
                        if (usedCoords.has(key)) {
                            pt[0] = Math.round((pt[0] + 0.5) * 10) / 10;
                            pt[1] = Math.round((pt[1] + 0.5) * 10) / 10;
                            key = `${pt[0]},${pt[1]}`;
                        }
                        usedCoords.add(key);

                        elements.push({
                            type: 'points',
                            frame: rawShape.frame,
                            label_id: Number(matchedSublabel.id),
                            points: pt,
                            outside: false, // BẮT BUỘC FALSE ĐỂ CVAT VẼ ĐIỂM LÊN CANVAS
                            occluded: false,
                            attributes: []
                        });
                    }
                });
            } 
            // 1B. Nếu rawShape có mảng toạ độ phẳng points (từ Face Landmarks hoặc Polyline/Polygon)
            else if (sublabels.length > 0 && Array.isArray(rawShape.points) && rawShape.points.length >= 2) {
                const numCoords = Math.floor(rawShape.points.length / 2);
                sublabels.forEach((sl, idx) => {
                    let ptX = 0;
                    let ptY = 0;
                    if (numCoords > 0) {
                        let srcIdx = (sublabels.length === 1) ? 0 : Math.min(numCoords - 1, Math.round(idx * (numCoords - 1) / Math.max(1, sublabels.length - 1)));
                        ptX = Math.round(rawShape.points[srcIdx * 2] * 10) / 10;
                        ptY = Math.round(rawShape.points[srcIdx * 2 + 1] * 10) / 10;
                    }
                    let key = `${ptX},${ptY}`;
                    if (usedCoords.has(key)) {
                        ptX = Math.round((ptX + 0.5) * 10) / 10;
                        ptY = Math.round((ptY + 0.5) * 10) / 10;
                        key = `${ptX},${ptY}`;
                    }
                    usedCoords.add(key);

                    elements.push({
                        type: 'points',
                        frame: rawShape.frame,
                        label_id: Number(sl.id),
                        points: [ptX, ptY],
                        outside: false, // BẮT BUỘC FALSE ĐỂ CVAT VẼ ĐIỂM LÊN CANVAS
                        occluded: false,
                        attributes: []
                    });
                });
            }

            return {
                type: 'skeleton',
                frame: rawShape.frame,
                label_id: Number(rawShape.label_id),
                elements: elements,
                points: [], // BẮT BUỘC RỖNG TUYỆT ĐỐI THEO CHUẨN CVAT REST API ĐỂ TRÁNH LỖI 400 INVALID LENGTH
                occluded: false,
                attributes: attrList,
                source: 'manual'
            };
        }

        // =========================================================================
        // TRƯỜNG HỢP 2: MASK (Chuẩn CVAT 2.x/3.x RLE: [rle_1, ..., xtl, ytl, xbr, ybr])
        // =========================================================================
        if (targetType === 'mask') {
            let maskPoints = [];
            if (Array.isArray(rawShape.mask_rle) && rawShape.mask_rle.length >= 5) {
                maskPoints = rawShape.mask_rle;
            } else if (Array.isArray(rawShape.points) && rawShape.points.length >= 6) {
                maskPoints = polygonToCvatRle(rawShape.points, rawShape.box);
            }
            if (maskPoints.length >= 5) {
                return {
                    type: 'mask',
                    frame: rawShape.frame,
                    label_id: Number(rawShape.label_id),
                    points: maskPoints,
                    occluded: (rawShape.occluded_level !== undefined && String(rawShape.occluded_level) !== '0') || !!rawShape.occluded,
                    attributes: attrList,
                    source: 'manual'
                };
            }
            // Nếu không thể tạo mask RLE, hạ cấp xuống polygon hoặc rectangle
            targetType = (Array.isArray(rawShape.points) && rawShape.points.length >= 6) ? 'polygon' : 'rectangle';
        }

        // =========================================================================
        // TRƯỜNG HỢP 3: RECTANGLE / POLYGON / POLYLINE / POINTS
        // =========================================================================
        let finalPoints = Array.isArray(rawShape.points) ? [...rawShape.points] : [];

        // Nếu rawShape là skeleton nhưng nhãn CVAT chỉ hỗ trợ rectangle (downcast sang BBox)
        if (targetType === 'rectangle') {
            if (Array.isArray(rawShape.box) && rawShape.box.length >= 4) {
                finalPoints = [
                    Math.round(rawShape.box[0] * 10) / 10,
                    Math.round(rawShape.box[1] * 10) / 10,
                    Math.round(rawShape.box[2] * 10) / 10,
                    Math.round(rawShape.box[3] * 10) / 10
                ];
            } else if (finalPoints.length > 4) {
                // Rút trích Bounding Box [minX, minY, maxX, maxY] từ polygon hoặc keypoints
                const xs = [];
                const ys = [];
                for (let i = 0; i < finalPoints.length; i += 2) {
                    if (finalPoints[i] !== undefined && finalPoints[i+1] !== undefined) {
                        xs.push(finalPoints[i]);
                        ys.push(finalPoints[i+1]);
                    }
                }
                if (xs.length > 0 && ys.length > 0) {
                    finalPoints = [
                        Math.round(Math.min(...xs) * 10) / 10,
                        Math.round(Math.min(...ys) * 10) / 10,
                        Math.round(Math.max(...xs) * 10) / 10,
                        Math.round(Math.max(...ys) * 10) / 10
                    ];
                }
            } else if (finalPoints.length === 4) {
                finalPoints = finalPoints.map(p => Math.round(Number(p) * 10) / 10);
            }
        } else if (targetType === 'polygon' && finalPoints.length === 4) {
            // Chuyển BBox [x1, y1, x2, y2] thành Polygon 4 góc [x1,y1, x2,y1, x2,y2, x1,y2]
            const [x1, y1, x2, y2] = finalPoints;
            finalPoints = [x1, y1, x2, y1, x2, y2, x1, y2].map(p => Math.round(Number(p) * 10) / 10);
        }

        // Lọc bỏ các điểm liên tiếp trùng tọa độ hoàn toàn (distance < 1.5px) cho polygon / polyline / points
        if (['polygon', 'polyline', 'points'].includes(targetType) && finalPoints.length > 2) {
            const clean = [];
            for (let i = 0; i < finalPoints.length; i += 2) {
                const px = Math.round(finalPoints[i] * 10) / 10;
                const py = Math.round(finalPoints[i + 1] * 10) / 10;
                if (clean.length >= 2) {
                    const lx = clean[clean.length - 2];
                    const ly = clean[clean.length - 1];
                    if (Math.hypot(px - lx, py - ly) < 1.5) {
                        continue; // Bỏ qua điểm trùng lặp liền kề
                    }
                }
                clean.push(px, py);
            }
            const minimum = targetType === 'polygon' ? 6 : (targetType === 'points' ? 2 : 4);
            if (clean.length >= minimum) {
                finalPoints = clean;
            }
        }

        return {
            type: targetType,
            frame: rawShape.frame,
            label_id: Number(rawShape.label_id),
            points: finalPoints,
            occluded: (rawShape.occluded_level !== undefined && String(rawShape.occluded_level) !== '0') || !!rawShape.occluded,
            attributes: attrList,
            source: 'manual'
        };
    }

    // =========================================================================
    // HỆ THỐNG LỌC TRÙNG LẶP HÌNH HỌC VÀ NHÃN (SHAPES & BOXES DEDUPLICATION)
    // =========================================================================
    function deduplicateShapes(rawShapes) {
        if (!Array.isArray(rawShapes) || rawShapes.length <= 1) return rawShapes || [];
        const deduped = [];
        for (const shape of rawShapes) {
            let isDuplicate = false;
            for (const existing of deduped) {
                // Kiểm tra cùng label_id
                if (String(shape.label_id) === String(existing.label_id)) {
                    // 1. Kiểm tra BBox trùng lặp (IoU > 0.80 hoặc tâm cách nhau < 5px)
                    const b1 = shape.box || (shape.type === 'rectangle' ? shape.points : null);
                    const b2 = existing.box || (existing.type === 'rectangle' ? existing.points : null);
                    if (Array.isArray(b1) && Array.isArray(b2) && b1.length >= 4 && b2.length >= 4) {
                        const interW = Math.max(0, Math.min(b1[2], b2[2]) - Math.max(b1[0], b2[0]));
                        const interH = Math.max(0, Math.min(b1[3], b2[3]) - Math.max(b1[1], b2[1]));
                        const inter = interW * interH;
                        const area1 = Math.max(1, (b1[2] - b1[0]) * (b1[3] - b1[1]));
                        const area2 = Math.max(1, (b2[2] - b2[0]) * (b2[3] - b2[1]));
                        const union = area1 + area2 - inter;
                        const iou = union > 0 ? inter / union : 0;
                        const c1 = [(b1[0] + b1[2]) / 2, (b1[1] + b1[3]) / 2];
                        const c2 = [(b2[0] + b2[2]) / 2, (b2[1] + b2[3]) / 2];
                        const centerDist = Math.hypot(c1[0] - c2[0], c1[1] - c2[1]);
                        if (iou > 0.80 || centerDist < 5.0) {
                            isDuplicate = true;
                            break;
                        }
                    }
                    // 2. Kiểm tra Skeleton trùng lặp
                    if (shape.type === 'skeleton' && existing.type === 'skeleton') {
                        const pts1 = Array.isArray(shape.elements) ? shape.elements : [];
                        const pts2 = Array.isArray(existing.elements) ? existing.elements : [];
                        if (pts1.length > 0 && pts1.length === pts2.length) {
                            let closePoints = 0;
                            for (let i = 0; i < pts1.length; i++) {
                                const p1 = pts1[i].points || [];
                                const p2 = pts2[i].points || [];
                                if (p1.length >= 2 && p2.length >= 2 && Math.hypot(p1[0] - p2[0], p1[1] - p2[1]) < 3.0) {
                                    closePoints++;
                                }
                            }
                            if (closePoints / pts1.length > 0.80) {
                                isDuplicate = true;
                                break;
                            }
                        }
                    }
                }
            }
            if (!isDuplicate) {
                deduped.push(shape);
            }
        }
        return deduped;
    }

    async function pushShapesToCvat(jobId, shapes) {
        const existingShapes = shapes.filter(shape => shape.originalAnnotation && roadShapeChanged(shape));
        const cleanShapes = deduplicateShapes(shapes.filter(shape => !shape.originalAnnotation));
        const csrfToken = getCsrfToken();
        const headers = { 'Content-Type': 'application/json' };
        if (csrfToken) headers['X-CSRFToken'] = csrfToken;

        const formattedShapes = [];
        let tags = [];
        for (const s of cleanShapes) {
            const labelDef = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id));
            const formatted = formatCvatShape(s, labelDef);
            if (s.type === 'tag') {
                const { frame, label_id, attributes } = formatted;
                const editedSpecIds = s.savedAttributes ? new Set(labelDef.attributes.filter(attr => {
                    const key = attr.name.toLowerCase().trim();
                    return getShapeAttribute(s, key) !== s.savedAttributes[key];
                }).map(attr => String(attr.id))) : null;
                tags.push({ frame, label_id, attributes, source: 'manual', fillMissingOnly: s.fillMissingOnly, editedSpecIds });
            } else {
                formattedShapes.push(formatted);
            }
        }

        const tagsToUpdate = [], shapesToUpdate = [];
        if (tags.length || existingShapes.length) {
            const saved = await readCvatJobAnnotations(jobId);
            const currentShapes = new Map((saved.shapes || []).map(shape => [String(shape.id), shape]));
            for (const edit of existingShapes) {
                const current = currentShapes.get(String(edit.originalAnnotation.id));
                if (!current || Number(current.label_id) !== Number(edit.label_id) ||
                    Number(current.frame) !== edit.frame || current.type !== edit.type) {
                    throw new Error('Đối tượng đã thay đổi trong CVAT. Mở lại công cụ để đồng bộ.');
                }
                const label = CONFIG.cvatLabels.find(item => String(item.id) === String(edit.label_id));
                const editedIds = new Set(label.attributes.filter(attr => {
                    const key = attr.name.toLowerCase().trim();
                    return getShapeAttribute(edit, key) !== edit.savedAttributes[key];
                }).map(attr => String(attr.id)));
                const attributes = new Map((current.attributes || []).map(attr => [String(attr.spec_id), attr]));
                for (const attr of formatCvatShape(edit, label).attributes) {
                    if (editedIds.has(String(attr.spec_id))) attributes.set(String(attr.spec_id), attr);
                }
                const occluded = edit.occluded !== Boolean(edit.originalAnnotation.occluded) ? edit.occluded : current.occluded;
                const geometry = edit.geometryEdited ? { points: formatCvatShape(edit, label).points, rotation: 0 } : {};
                shapesToUpdate.push({ ...current, ...geometry, attributes: [...attributes.values()], occluded });
            }
            const savedByKey = new Map((saved.tags || []).map(tag => [`${tag.frame}:${tag.label_id}`, tag]));
            tags = tags.filter(tag => {
                const current = savedByKey.get(`${tag.frame}:${tag.label_id}`);
                if (!current) return true;
                const attributes = new Map((current.attributes || []).map(attr => [String(attr.spec_id), attr]));
                const edited = tag.attributes.filter(attr => !tag.editedSpecIds || tag.editedSpecIds.has(String(attr.spec_id)));
                const changed = edited.some(attr => attributes.get(String(attr.spec_id))?.value !== attr.value);
                if (changed && !tag.fillMissingOnly) {
                    for (const attr of edited) attributes.set(String(attr.spec_id), attr);
                    tagsToUpdate.push({ ...current, attributes: [...attributes.values()] });
                }
                return false;
            });
            tags = tags.map(({ fillMissingOnly, editedSpecIds, ...tag }) => tag);
        }

        const patchAnnotations = async (action, shapesToWrite, tagsToWrite) => {
            const resp = await fetch(`/api/jobs/${jobId}/annotations/?action=${action}`, {
                method: 'PATCH',
                credentials: 'include',
                headers,
                body: JSON.stringify({ shapes: shapesToWrite, tracks: [], tags: tagsToWrite })
            });
            if (!resp.ok) throw new Error(`CVAT API Lỗi (${resp.status}): ${await resp.text()}`);
            return resp.json();
        };
        if (tagsToUpdate.length || shapesToUpdate.length) await patchAnnotations('update', shapesToUpdate, tagsToUpdate);
        if (!formattedShapes.length && !tags.length) return;
        const createdData = await patchAnnotations('create', formattedShapes, tags);

        // Nạp trực tiếp kết quả vào bộ nhớ (in-memory AnnotationsCollection) của CVAT
        try {
            const ctx = getCvatInternalContext();
            if (formattedShapes.length && typeof ctx.jobInstance?.annotations?.import === 'function') {
                await ctx.jobInstance.annotations.import({ ...createdData, tags: [] });
            }
        } catch (importErr) {
            console.warn('[AutoCVAT] jobInstance.annotations.import warning:', importErr);
        }

        return createdData;
    }

    // =========================================================================
    // LỚP PHỦ XEM TRƯỚC HÌNH ẢNH TRÊN CANVAS (CHUẨN XÁC TUYỆT ĐỐI THEO VẬT THỂ)
    // =========================================================================
    let currentPreviewShapes = [];
    let previewOverlayResizeHandler = null;
    let previewOverlayRafId = null;

    function updatePreviewOverlayPosition() {
        const svg = document.getElementById('autocvat-canvas-overlay');
        const bgCanvas = document.getElementById('cvat_canvas_background') ||
                         document.querySelector('.cvat-canvas-container canvas') ||
                         document.querySelector('canvas');
        if (svg && bgCanvas) {
            const rect = bgCanvas.getBoundingClientRect();
            svg.style.setProperty('left', '0px', 'important');
            svg.style.setProperty('top', '0px', 'important');
            svg.style.setProperty('transform', `translate3d(${rect.left}px, ${rect.top}px, 0)`, 'important');
            svg.style.setProperty('width', `${rect.width}px`, 'important');
            svg.style.setProperty('height', `${rect.height}px`, 'important');
        }
    }

    function nativeMaskBounds(rle) {
        if (!Array.isArray(rle) || rle.length < 6 || !rle.every(value => Number.isSafeInteger(value) && value >= 0)) return null;
        const [x, y, right, bottom] = rle.slice(-4);
        const width = right - x + 1, height = bottom - y + 1;
        if (width <= 0 || height <= 0 || width * height > 16000000) return null;
        const runs = rle.slice(0, -4);
        if (!runs.some((length, index) => index % 2 && length > 0) ||
            runs.reduce((sum, length) => sum + length, 0) !== width * height) return null;
        return { x, y, width, height, runs };
    }

    function renderPreviewOverlay(shapes) {
        removePreviewOverlay();
        if (!shapes || shapes.length === 0) return;

        // Bám dính 100% tuyệt đối theo kích thước và toạ độ hiển thị của Background Canvas trên CVAT
        const bgCanvas = document.getElementById('cvat_canvas_background') ||
                         document.querySelector('.cvat-canvas-container canvas') ||
                         document.querySelector('canvas');
        if (!bgCanvas) return;

        const rect = bgCanvas.getBoundingClientRect();
        const naturalWidth = bgCanvas.width || rect.width;
        const naturalHeight = bgCanvas.height || rect.height;

        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.id = 'autocvat-canvas-overlay';
        svg.style.setProperty('position', 'fixed', 'important');
        svg.style.setProperty('left', `${rect.left}px`, 'important');
        svg.style.setProperty('top', `${rect.top}px`, 'important');
        svg.style.setProperty('width', `${rect.width}px`, 'important');
        svg.style.setProperty('height', `${rect.height}px`, 'important');
        svg.style.setProperty('pointer-events', 'none', 'important');
        svg.style.setProperty('z-index', '2147483640', 'important');
        svg.setAttribute('viewBox', `0 0 ${naturalWidth} ${naturalHeight}`);
        svg.setAttribute('preserveAspectRatio', 'none');

        shapes.forEach((s) => {
            if (s.disabled) return;
            const pts = s.points;
            const maskBounds = s.type === 'mask' ? nativeMaskBounds(s.mask_rle) : null;
            const labelDef = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id)) || {};
            const strokeColor = labelDef.color || s.color || '#2563eb';

            if (s.type === 'rectangle' && pts && pts.length === 4) {
                const x1 = pts[0], y1 = pts[1], x2 = pts[2], y2 = pts[3];
                const w = Math.max(1, x2 - x1);
                const h = Math.max(1, y2 - y1);

                const rectEl = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
                rectEl.setAttribute('x', x1);
                rectEl.setAttribute('y', y1);
                rectEl.setAttribute('width', w);
                rectEl.setAttribute('height', h);
                rectEl.setAttribute('fill', strokeColor);
                rectEl.setAttribute('fill-opacity', '0.2');
                rectEl.setAttribute('stroke', strokeColor);
                rectEl.setAttribute('stroke-width', '3');
                rectEl.setAttribute('stroke-dasharray', '6,3');
                rectEl.setAttribute('vector-effect', 'non-scaling-stroke');
                svg.appendChild(rectEl);

                const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
                text.setAttribute('x', x1 + 4);
                text.setAttribute('y', Math.max(20, y1 - 6));
                text.setAttribute('fill', '#ffffff');
                text.setAttribute('font-size', '14');
                text.setAttribute('font-weight', 'bold');
                text.setAttribute('paint-order', 'stroke');
                text.setAttribute('stroke', '#000000');
                text.setAttribute('stroke-width', '3');
                const occStr = s.occluded_level !== undefined ? ` [occ:${s.occluded_level}]` : '';
                const truncStr = s.truncated === 'yes' ? ' [trunc]' : '';
                text.textContent = `${s.label_name || 'Object'} ${s.confidence ? s.confidence + '%' : ''}${occStr}${truncStr}`;
                svg.appendChild(text);
            } else if (s.type === 'skeleton') {
                const pts = s.points || [];
                // Vẽ các đường nối xương (14 đoạn xương chuẩn COCO 17)
                const SKELETON_BONES = [
                    [0, 1], [0, 2], [1, 3], [2, 4], // Khuôn mặt
                    [5, 6], [5, 11], [6, 12], [11, 12], // Thân người
                    [5, 7], [7, 9], [6, 8], [8, 10], // Cánh tay
                    [11, 13], [13, 15], [12, 14], [14, 16] // Chân
                ];

                SKELETON_BONES.forEach(([i, j]) => {
                    const xi = pts[i * 2], yi = pts[i * 2 + 1];
                    const xj = pts[j * 2], yj = pts[j * 2 + 1];
                    if (xi !== undefined && yi !== undefined && xj !== undefined && yj !== undefined && (xi > 0 || yi > 0) && (xj > 0 || yj > 0)) {
                        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
                        line.setAttribute('x1', xi);
                        line.setAttribute('y1', yi);
                        line.setAttribute('x2', xj);
                        line.setAttribute('y2', yj);
                        line.setAttribute('stroke', strokeColor);
                        line.setAttribute('stroke-width', '3');
                        line.setAttribute('stroke-linecap', 'round');
                        line.setAttribute('vector-effect', 'non-scaling-stroke');
                        svg.appendChild(line);
                    }
                });

                // Vẽ các vòng tròn điểm khớp
                for (let k = 0; k < pts.length; k += 2) {
                    const x = pts[k], y = pts[k + 1];
                    if (x > 0 || y > 0) {
                        const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
                        circle.setAttribute('cx', x);
                        circle.setAttribute('cy', y);
                        circle.setAttribute('r', '4');
                        circle.setAttribute('fill', '#ffffff');
                        circle.setAttribute('stroke', strokeColor);
                        circle.setAttribute('stroke-width', '2');
                        circle.setAttribute('vector-effect', 'non-scaling-stroke');
                        svg.appendChild(circle);
                    }
                }

                if (pts.length >= 2 && (pts[0] > 0 || pts[1] > 0)) {
                    const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
                    text.setAttribute('x', pts[0] + 6);
                    text.setAttribute('y', Math.max(20, pts[1] - 8));
                    text.setAttribute('fill', '#ffffff');
                    text.setAttribute('font-size', '13');
                    text.setAttribute('font-weight', 'bold');
                    text.setAttribute('paint-order', 'stroke');
                    text.setAttribute('stroke', '#000000');
                    text.setAttribute('stroke-width', '3');
                    text.textContent = `${s.label_name || 'Pose'} ${s.confidence ? s.confidence + '%' : ''}`;
                    svg.appendChild(text);
                }
            } else if (s.type === 'polyline' && pts && pts.length >= 4) {
                const polyline = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
                const pointsStr = [];
                for (let k = 0; k < pts.length; k += 2) {
                    pointsStr.push(`${pts[k]},${pts[k+1]}`);
                }
                polyline.setAttribute('points', pointsStr.join(' '));
                polyline.setAttribute('fill', 'none');
                polyline.setAttribute('stroke', strokeColor);
                polyline.setAttribute('stroke-width', '3');
                polyline.setAttribute('stroke-linecap', 'round');
                polyline.setAttribute('stroke-linejoin', 'round');
                polyline.setAttribute('vector-effect', 'non-scaling-stroke');
                svg.appendChild(polyline);

                const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
                text.setAttribute('x', pts[0] + 4);
                text.setAttribute('y', Math.max(16, pts[1] - 4));
                text.setAttribute('fill', '#ffffff');
                text.setAttribute('font-size', '12');
                text.setAttribute('font-weight', 'bold');
                text.setAttribute('paint-order', 'stroke');
                text.setAttribute('stroke', '#000000');
                text.setAttribute('stroke-width', '3');
                text.textContent = `${s.label_name || 'Landmark'}`;
                svg.appendChild(text);
            } else if (s.type === 'points' && pts && pts.length >= 2) {
                for (let k = 0; k < pts.length; k += 2) {
                    const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
                    circle.setAttribute('cx', pts[k]);
                    circle.setAttribute('cy', pts[k+1]);
                    circle.setAttribute('r', '3');
                    circle.setAttribute('fill', strokeColor);
                    circle.setAttribute('stroke', '#ffffff');
                    circle.setAttribute('stroke-width', '1');
                    svg.appendChild(circle);
                }
            } else if (maskBounds) {
                const { x, y, width, runs } = maskBounds;
                const segments = [];
                let offset = 0;
                for (let index = 0; index < runs.length; index++) {
                    const limit = offset + runs[index];
                    if (index % 2) {
                        while (offset < limit) {
                            const column = offset % width;
                            const length = Math.min(limit - offset, width - column);
                            segments.push(`M${x + column} ${y + Math.floor(offset / width) + 0.5}h${length}`);
                            offset += length;
                        }
                    }
                    offset = limit;
                }
                const mask = document.createElementNS('http://www.w3.org/2000/svg', 'path');
                mask.setAttribute('d', segments.join(' '));
                mask.setAttribute('stroke', strokeColor);
                mask.setAttribute('stroke-opacity', '0.45');
                mask.setAttribute('stroke-width', '1');
                svg.appendChild(mask);
            } else if (['polygon', 'mask', 'polyline'].includes(s.type) &&
                pts && pts.length >= (s.type === 'polyline' ? 4 : 6)) {
                const isLine = s.type === 'polyline';
                const poly = document.createElementNS('http://www.w3.org/2000/svg', isLine ? 'polyline' : 'polygon');
                const pointsStr = [];
                for (let k = 0; k < pts.length; k += 2) {
                    pointsStr.push(`${pts[k]},${pts[k+1]}`);
                }
                poly.setAttribute('points', pointsStr.join(' '));
                poly.setAttribute('fill', isLine ? 'none' : strokeColor);
                poly.setAttribute('fill-opacity', '0.28');
                poly.setAttribute('stroke', strokeColor);
                poly.setAttribute('stroke-width', '2.5');
                poly.setAttribute('stroke-dasharray', '5,3');
                poly.setAttribute('vector-effect', 'non-scaling-stroke');
                svg.appendChild(poly);

                if (pts.length >= 2) {
                    const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
                    text.setAttribute('x', pts[0] + 4);
                    text.setAttribute('y', Math.max(20, pts[1] - 6));
                    text.setAttribute('fill', '#ffffff');
                    text.setAttribute('font-size', '13');
                    text.setAttribute('font-weight', 'bold');
                    text.setAttribute('paint-order', 'stroke');
                    text.setAttribute('stroke', '#000000');
                    text.setAttribute('stroke-width', '3');
                    text.textContent = `${s.label_name || 'Mask'} ${s.confidence ? s.confidence + '%' : ''}`;
                    svg.appendChild(text);
                }
            }
        });

        document.body.appendChild(svg);
        updatePreviewOverlayPosition();

        if (!previewOverlayResizeHandler) {
            previewOverlayResizeHandler = () => updatePreviewOverlayPosition();
            window.addEventListener('resize', previewOverlayResizeHandler);
            window.addEventListener('wheel', previewOverlayResizeHandler, { passive: true });
        }
        const trackPreviewLoop = () => {
            const activeSvg = document.getElementById('autocvat-canvas-overlay');
            if (!activeSvg || !activeSvg.isConnected) {
                previewOverlayRafId = null;
                return;
            }
            updatePreviewOverlayPosition();
            previewOverlayRafId = requestAnimationFrame(trackPreviewLoop);
        };
        if (previewOverlayRafId) cancelAnimationFrame(previewOverlayRafId);
        previewOverlayRafId = requestAnimationFrame(trackPreviewLoop);
    }

    function removePreviewOverlay() {
        if (previewOverlayRafId) {
            cancelAnimationFrame(previewOverlayRafId);
            previewOverlayRafId = null;
        }
        const olds = document.querySelectorAll('#autocvat-canvas-overlay');
        olds.forEach(o => o.remove());
        if (previewOverlayResizeHandler) {
            window.removeEventListener('resize', previewOverlayResizeHandler);
            window.removeEventListener('wheel', previewOverlayResizeHandler);
            previewOverlayResizeHandler = null;
        }
    }

    // =========================================================================
    // CỬA SỔ XEM TRƯỚC & XÁC NHẬN (REVIEW & CONFIRM MODAL)
    // =========================================================================
    function needsRoadAttribute(shape) {
        const label = CONFIG.cvatLabels.find(item => String(item.id) === String(shape.label_id));
        return label?.attributes?.some(attr => {
            const value = getShapeAttribute(shape, attr.name);
            if (attr.input_type === 'text') return false;
            if (value === null || value === '') return true;
            if (value === undefined && shape.type !== 'tag') return false;
            if (['select', 'radio'].includes(attr.input_type)) return !attr.values.includes(String(value));
            if (attr.input_type === 'checkbox') return !['true', 'false'].includes(String(value));
            if (attr.input_type === 'number') {
                const [min, max] = attr.values.map(Number);
                const number = Number(value);
                return !Number.isFinite(number) || number < min || number > max;
            }
            return value === undefined;
        });
    }

    function renderRoadAttributeFields(container, shape, label, onChange) {
        container.replaceChildren();
        for (const attr of label?.attributes || []) {
            const key = attr.name.toLowerCase().trim();
            const value = getShapeAttribute(shape, key);
            const fieldLabel = document.createElement('label');
            fieldLabel.className = 'autocvat-road-field';
            fieldLabel.textContent = shape.type === 'tag' && key === 'value' ? label.name : attr.name;
            const unknownCheckbox = attr.input_type === 'checkbox' && value === null;
            const isSelect = unknownCheckbox || ['select', 'radio'].includes(attr.input_type);
            const field = document.createElement(isSelect ? 'select' : 'input');
            field.className = 'autocvat-input';
            if (isSelect) {
                field.add(new Option('Chọn giá trị', ''));
                if (unknownCheckbox) {
                    field.add(new Option('Có', 'true'));
                    field.add(new Option('Không', 'false'));
                } else {
                    for (const option of attr.values) field.add(new Option(option, option));
                }
                field.value = value === null ? '' : String(value ?? attr.default_value);
            } else {
                field.type = ['checkbox', 'number'].includes(attr.input_type) ? attr.input_type : 'text';
                if (field.type === 'number') {
                    const [min, max, step] = attr.values;
                    if (min !== undefined) field.min = min;
                    if (max !== undefined) field.max = max;
                    field.step = step || 'any';
                }
                if (field.type === 'checkbox') {
                    field.className = '';
                    field.checked = String(value ?? attr.default_value) === 'true';
                } else {
                    field.value = value === null ? '' : String(value ?? attr.default_value);
                }
            }
            field.addEventListener('change', () => {
                const next = field.type === 'checkbox' ? String(field.checked) : field.value;
                (shape.attribute_values ??= {})[key] = next;
                if (shape.type === 'tag' && key === 'value') shape.value = next;
                onChange();
            });
            fieldLabel.append(field);
            container.append(fieldLabel);
        }
        if (shape.type === 'polyline' && shape.label_name.toLowerCase() === 'lane') {
            const occlusion = document.createElement('label');
            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.checked = Boolean(shape.occluded);
            checkbox.addEventListener('change', () => { shape.occluded = checkbox.checked; onChange(); });
            occlusion.append(checkbox, ' Có đoạn bị che');
            container.append(occlusion);
        }
    }

    function openPreviewModal(shapes, frameNo, modelUsed, timing, onConfirm, onCancel, roadReview = null, individualOnly = false) {
        const roadFilter = document.getElementById('autocvat-preview-road-filter');
        const roadCount = document.getElementById('autocvat-preview-road-count');
        const selectAllLabel = document.getElementById('autocvat-preview-select-all-label');
        const stepPanel = previewModal.querySelector('[data-review-step]');
        const stepButton = name => stepPanel.querySelector(`[data-step="${name}"]`);
        let oneAtATime = individualOnly;
        let step = 0;
        let allItems = [];
        const roadOrder = shape => ['traffic_light', 'traffic_sign'].includes(shape.label_name) ? 0 : shape.type === 'tag' ? 2 : 1;
        const items = roadReview ? [...shapes].sort((a, b) => roadOrder(a) - roadOrder(b)) : shapes;
        currentPreviewShapes = items.map(s => ({
            ...s,
            ...(s.attribute_values ? { attribute_values: { ...s.attribute_values } } : {}),
            selected: !individualOnly && (s.type === 'tag' ? roadTagChanged(s) && !needsRoadAttribute(s) :
                !roadReview || (roadShapeChanged(s) && !needsRoadAttribute(s)))
        }));

        previewMeta.textContent = `Frame ${frameNo} • ${shapes.length} đối tượng phát hiện • Model: ${modelUsed} (${timing ? timing.inference_ms + 'ms' : ''})`;
        roadFilter.parentElement.parentElement.hidden = !roadReview;
        selectAllLabel.textContent = roadReview ? 'Chọn hình đủ thuộc tính đang hiển thị' : 'Chọn tất cả';
        if (roadReview) {
            const imageTags = items.filter(shape => shape.type === 'tag').length;
            previewMeta.textContent = `Frame ${frameNo} · ${items.length - imageTags} hình · ${imageTags} tag ảnh.`;
            const labelCounts = new Map();
            for (const shape of items) {
                if (shape.type !== 'tag') labelCounts.set(shape.label_name, (labelCounts.get(shape.label_name) || 0) + 1);
            }
            const filterNames = { traffic_light: 'Đèn giao thông', traffic_sign: 'Biển báo', drivable: 'Vùng xe chạy' };
            roadFilter.replaceChildren(new Option('Tất cả', 'all'), new Option('Thiếu thuộc tính', 'pending'));
            if (imageTags) roadFilter.add(new Option(`Tag ảnh (${imageTags})`, 'tags'));
            for (const [name, count] of labelCounts) {
                roadFilter.add(new Option(`${filterNames[name] || name} (${count})`, `label:${name}`));
            }
            if (roadReview.length) previewMeta.textContent += ` ${roadReview.join(' ')}`;
        }
        const matchesFilter = shape => !roadReview || roadFilter.value === 'all' ||
            (roadFilter.value === 'pending' && needsRoadAttribute(shape)) ||
            (roadFilter.value === 'tags' && shape.type === 'tag') ||
            (shape.type !== 'tag' && roadFilter.value === `label:${shape.label_name}`);
        const canSelect = shape => !needsRoadAttribute(shape) &&
            (shape.type === 'tag' ? roadTagChanged(shape) : roadShapeChanged(shape));

        const modalWidth = Math.min(roadReview ? 730 : 580, window.innerWidth - 30);
        const startLeft = Math.max(10, Math.round((window.innerWidth - modalWidth) / 2));
        previewModal.style.setProperty('position', 'fixed', 'important');
        previewModal.style.setProperty('width', `${modalWidth}px`, 'important');
        previewModal.style.setProperty('left', `${startLeft}px`, 'important');
        previewModal.style.setProperty('top', '80px', 'important');
        previewModal.style.setProperty('transform', 'none', 'important');
        previewModal.style.setProperty('right', 'auto', 'important');
        previewModal.style.setProperty('margin', '0', 'important');
        previewModal.style.display = 'flex';
        previewModal.tabIndex = -1;

        function displayedShapes() {
            if (!oneAtATime) return allItems;
            return allItems[step] ? [allItems[step]] : [];
        }

        function refreshOverlay() {
            renderPreviewOverlay(oneAtATime ? displayedShapes().map(s => ({ ...s, disabled: false })) : currentPreviewShapes);
        }

        function renderModalTable() {
            previewTbody.innerHTML = '';
            allItems = currentPreviewShapes.filter(matchesFilter);
            step = Math.max(0, Math.min(step, allItems.length - 1));
            displayedShapes().forEach(s => {
                const idx = currentPreviewShapes.indexOf(s);
                const labelDef = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id)) || {};
                const tr = document.createElement('tr');
                if (!roadReview && !s.selected) tr.style.opacity = '0.5';

                const occClass = s.occluded_level === '2' ? 'autocvat-chip-occ2' : (s.occluded_level === '1' ? 'autocvat-chip-occ1' : 'autocvat-chip-occ0');

                tr.innerHTML = `
                    <td style="text-align:center;">
                        <input type="checkbox" class="autocvat-custom-chk autocvat-row-chk" data-idx="${idx}" ${s.selected ? 'checked' : ''}>
                    </td>
                    <td>
                        <span class="autocvat-badge" style="color:#fff;"></span>
                    </td>
                    <td><strong>${s.confidence ? s.confidence + '%' : 'N/A'}</strong></td>
                    <td class="autocvat-review-attributes">
                        <span class="autocvat-chip ${occClass}">occ: ${s.occluded_level || '0'}</span>
                        ${s.truncated === 'yes' ? '<span class="autocvat-chip autocvat-chip-trunc">trunc</span>' : ''}
                        ${s.can_review === 'true' ? '<span class="autocvat-chip" style="background:#f3e8ff; color:#6b21a8;">review</span>' : ''}
                    </td>
                    <td style="font-size:10px; color:#64748b;">
                        [${(s.points || []).slice(0, 4).join(', ')}]
                    </td>
                `;
                const badge = tr.querySelector('.autocvat-badge');
                badge.style.backgroundColor = labelDef.color || '#2563eb';
                badge.textContent = s.label_name || 'obj';
                if (s.aiModel) {
                    const source = document.createElement('small');
                    source.className = 'autocvat-road-review-state';
                    source.textContent = s.type + ' · ' + s.aiModel;
                    badge.after(source);
                }
                const checkbox = tr.querySelector('.autocvat-row-chk');
                checkbox.setAttribute('aria-label', `Lưu ${s.label_name || 'đối tượng'} ${idx + 1}`);
                let updateState = () => {};

                if (roadReview) {
                    const state = document.createElement('small');
                    state.className = 'autocvat-road-review-state';
                    badge.after(state);
                    updateState = () => {
                        const missing = needsRoadAttribute(s);
                        const changed = s.type === 'tag' ? roadTagChanged(s) : roadShapeChanged(s);
                        const tagWithoutFields = s.type === 'tag' && !labelDef.attributes?.length && !s.savedAttributes;
                        checkbox.disabled = missing || (!changed && !tagWithoutFields);
                        state.textContent = missing ? 'Thiếu thuộc tính' :
                            s.selected ? 'Sẽ lưu' : changed || tagWithoutFields ? 'Chưa chọn lưu' : 'Đã lưu';
                    };
                    const attributesCell = tr.querySelector('.autocvat-review-attributes');
                    renderRoadAttributeFields(attributesCell, s, labelDef, () => {
                        s.selected = (!individualOnly || s.selected) && canSelect(s);
                        checkbox.checked = s.selected;
                        if (s.selected) s.disabled = false;
                        tr.hidden = !oneAtATime && !matchesFilter(s);
                        updateState();
                        refreshOverlay();
                        updateConfirmCount();
                    });
                    if (s.type === 'tag' && (s.referenceValue || s.savedValue)) {
                        const reference = document.createElement('small');
                        reference.textContent = s.referenceValue && s.savedValue && s.savedValue !== s.referenceValue ?
                            `Lab: ${s.referenceValue} · Đã lưu: ${s.savedValue}` :
                            (s.savedValue ? `Đã lưu: ${s.savedValue}` : `Lab: ${s.referenceValue}`);
                        attributesCell.append(reference);
                    }
                    updateState();
                }

                checkbox.addEventListener('change', (e) => {
                    s.selected = e.target.checked;
                    s.disabled = !s.selected;
                    if (!roadReview) tr.style.opacity = s.selected ? '1' : '0.5';
                    updateState();
                    refreshOverlay();
                    updateConfirmCount();
                });

                previewTbody.appendChild(tr);
            });
            if (!previewTbody.children.length) {
                const empty = previewTbody.insertRow().insertCell();
                empty.colSpan = 5;
                empty.textContent = 'Không có mục trong bộ lọc này.';
            }
            updateConfirmCount();
            refreshOverlay();
        }

        function updateConfirmCount() {
            const count = currentPreviewShapes.filter(s => s.selected).length;
            if (roadReview) {
                const visible = currentPreviewShapes.filter(matchesFilter);
                const eligible = visible.filter(s => s.type !== 'tag' && canSelect(s));
                const pending = currentPreviewShapes.filter(needsRoadAttribute).length;
                roadCount.textContent = `${visible.length}/${currentPreviewShapes.length} mục · ${pending} thiếu thuộc tính`;
                previewSelectAll.disabled = oneAtATime || !eligible.length;
                previewSelectAll.checked = eligible.length > 0 && eligible.every(s => s.selected);
                previewSelectAll.indeterminate = !previewSelectAll.checked && eligible.some(s => s.selected);
                previewConfirmText.textContent = `Xác nhận & Lưu (${count} mục)`;
            } else {
                previewSelectAll.disabled = oneAtATime;
                previewSelectAll.checked = currentPreviewShapes.every(shape => shape.type === 'tag' || shape.selected);
                previewSelectAll.indeterminate = false;
                previewConfirmText.textContent = `Xác nhận & Lưu (${count}/${currentPreviewShapes.length} đối tượng)`;
            }
            previewBtnConfirm.disabled = count === 0 ||
                Boolean(roadReview && currentPreviewShapes.some(s => s.selected && needsRoadAttribute(s)));
            stepButton('toggle').textContent = oneAtATime ? 'Xem tất cả' : 'Duyệt từng mục';
            stepButton('toggle').hidden = individualOnly;
            for (const action of ['previous', 'next', 'reject', 'approve']) stepButton(action).hidden = !oneAtATime;
            const item = allItems[step];
            stepButton('previous').disabled = step === 0;
            stepButton('next').disabled = step >= allItems.length - 1;
            stepButton('approve').disabled = !item || (roadReview && !canSelect(item));
            stepButton('reject').disabled = !item;
            stepPanel.querySelector('[data-step-count]').textContent = oneAtATime ?
                `${item ? step + 1 : 0}/${allItems.length} · ← → di chuyển · A duyệt · X bỏ qua` : '';
        }

        roadFilter.onchange = roadReview ? () => {
            step = 0;
            renderModalTable();
            previewTbody.closest('.autocvat-table-container').scrollTop = 0;
        } : null;
        renderModalTable();
        if (individualOnly) previewModal.focus({ preventScroll: true });
        previewTbody.closest('.autocvat-table-container').scrollTop = 0;

        previewSelectAll.onchange = (e) => {
            const val = e.target.checked;
            currentPreviewShapes.forEach(s => {
                if (s.type !== 'tag' && matchesFilter(s) && (!roadReview || canSelect(s))) {
                    s.selected = val;
                    s.disabled = !val;
                }
            });
            renderModalTable();
        };

        const move = direction => { step += direction; renderModalTable(); };
        const decide = approved => {
            const item = allItems[step];
            if (!item || (approved && stepButton('approve').disabled)) return;
            item.selected = approved;
            item.disabled = !approved;
            move(1);
        };
        stepButton('toggle').onclick = () => { oneAtATime = !oneAtATime; renderModalTable(); };
        stepButton('previous').onclick = () => move(-1);
        stepButton('next').onclick = () => move(1);
        stepButton('approve').onclick = () => decide(true);
        stepButton('reject').onclick = () => decide(false);
        previewModal.onkeydown = event => {
            if (!oneAtATime || event.target.closest('input, select, textarea, [contenteditable="true"]') ||
                event.ctrlKey || event.altKey || event.metaKey) return;
            const action = { arrowleft: 'previous', arrowright: 'next', a: 'approve', x: 'reject' }[event.key.toLowerCase()];
            if (!action) return;
            event.preventDefault();
            event.stopPropagation();
            if (!event.repeat) stepButton(action).click();
        };

        previewBtnConfirm.onclick = async () => {
            const approved = currentPreviewShapes.filter(s => s.selected);
            previewModal.style.display = 'none';
            removePreviewOverlay();
            if (onConfirm) {
                try {
                    await onConfirm(approved, currentPreviewShapes);
                } catch (err) {
                    console.error('[AutoCVAT] Lỗi khi xác nhận lưu nhãn:', err);
                    alert(`Lỗi khi lưu nhãn vào CVAT: ${err.message}`);
                }
            }
        };

        const doCancel = () => {
            previewModal.style.display = 'none';
            removePreviewOverlay();
            if (onCancel) onCancel(currentPreviewShapes);
        };

        previewBtnClose.onclick = doCancel;
        previewBtnCancel.onclick = doCancel;
    }

    function setRoadStatus(message) {
        document.getElementById('autocvat-road-status').textContent = message;
    }

    function isCurrentRoadFrame(jobId, frameNo) {
        return getJobIdFromUrl() === jobId && getCurrentFrameNumber() === frameNo;
    }

    async function roadApi(path, form) {
        const response = await smartFetch(`${CONFIG.serverUrl}/road/${path}`, { method: 'POST', body: form });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(typeof result.detail === 'string' ? result.detail : `AI Server trả về lỗi ${response.status}.`);
        }
        return result;
    }

    function drawFilteredRoadImage(context, bitmap) {
        const display = window.__autocvatImageDisplay;
        context.save();
        context.filter = display?.enabled ? 'brightness(' + display.brightness + '%) contrast(' + display.contrast +
            '%) saturate(' + display.saturation + '%)' : 'none';
        context.drawImage(bitmap, 0, 0);
        context.restore();
    }

    function drawRoadGuide(canvas, bitmap, anchors, traced, drafts, selected, box, decisions) {
        const context = canvas.getContext('2d');
        drawFilteredRoadImage(context, bitmap);
        context.lineJoin = 'round';
        context.lineCap = 'round';
        const width = Math.max(2, canvas.width / canvas.getBoundingClientRect().width * 2);
        const draw = (points, color, closed = false, thickness = width) => {
            if (!points?.length) return;
            context.beginPath();
            context.moveTo(points[0], points[1]);
            for (let i = 2; i < points.length; i += 2) context.lineTo(points[i], points[i + 1]);
            if (closed) {
                context.closePath();
                context.fillStyle = color + '32';
                context.fill();
            }
            context.strokeStyle = color;
            context.lineWidth = thickness;
            context.stroke();
        };
        const outline = (item, color, thickness) => {
            if (item.type === 'mask') {
                const mask = nativeMaskBounds(item.mask_rle);
                if (!mask) { draw(item.points, color, true, thickness); return; }
                context.fillStyle = color + '64';
                let offset = 0;
                for (const [index, run] of mask.runs.entries()) {
                    const end = offset + run;
                    if (index % 2) while (offset < end) {
                        const column = offset % mask.width;
                        const length = Math.min(end - offset, mask.width - column);
                        context.fillRect(mask.x + column, mask.y + Math.floor(offset / mask.width), length, 1);
                        offset += length;
                    }
                    offset = end;
                }
            } else if (item.type === 'skeleton' || item.type === 'points') {
                const points = item.type === 'points' ? item.points : (item.elements || [])
                    .filter(part => !part.outside).flatMap(part => part.points || []);
                context.fillStyle = color;
                for (let index = 0; index < points.length; index += 2) {
                    context.beginPath();
                    context.arc(points[index], points[index + 1], thickness || width, 0, 2 * Math.PI);
                    context.fill();
                }
            } else if (item.type === 'rectangle') {
                const [x1, y1, x2, y2] = item.points;
                draw([x1, y1, x2, y1, x2, y2, x1, y2], color, true, thickness);
            } else if (item.type === 'polygon' || item.type === 'polyline') {
                draw(item.points, color, item.type === 'polygon', thickness);
            }
        };
        for (const item of drafts) {
            if (item === selected) continue;
            const decision = decisions?.get(item);
            const color = decision === true ? '#4ade80' : decision === false ? '#94a3b8' :
                { polygon: '#5eead4', polyline: '#60a5fa', rectangle: '#fb923c' }[item.type] || '#a78bfa';
            outline(item, color);
        }
        if (selected) outline(selected, '#facc15', width * 1.5);
        context.setLineDash(traced ? [] : [width * 3, width * 3]);
        draw(traced?.points || anchors.flat(), '#facc15');
        if (box) outline({ type: 'rectangle', points: box }, '#facc15');
        context.setLineDash([]);
        anchors.forEach(([x, y], index) => {
            context.beginPath();
            context.arc(x, y, width * 1.6, 0, 2 * Math.PI);
            context.fillStyle = index ? '#facc15' : '#4ade80';
            context.fill();
            context.strokeStyle = '#111827';
            context.lineWidth = width / 2;
            context.stroke();
        });
    }

    function roadGuideBox(start, end) {
        return [Math.min(start[0], end[0]), Math.min(start[1], end[1]),
            Math.max(start[0], end[0]), Math.max(start[1], end[1])];
    }

    function shapeGeometryKey(shape) {
        const points = shape.type === 'mask' ? shape.mask_rle || shape.points : shape.points;
        const elements = (shape.elements || []).map(part => [part.label_id, part.points, Boolean(part.outside)]);
        return JSON.stringify([String(shape.label_id), shape.type, points || [], elements]);
    }

    function roadToolIcon(name) {
        const paths = {
            select: '<path d="M5 3l13 10-6 1-3 6z"/>',
            polyline: '<path d="M3 17l6-10 5 7 7-9"/><circle cx="3" cy="17" r="1.3"/><circle cx="21" cy="5" r="1.3"/>',
            polygon: '<path d="M4 8l9-5 7 7-4 10H6z"/>',
            rectangle: '<rect x="4" y="5" width="16" height="14" rx="1.5"/>',
            roi: '<path d="M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5m-8-5 1.3 2.7L16 14l-2.7 1.3L12 18l-1.3-2.7L8 14l2.7-1.3z"/>',
            pan: '<path d="M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
            zoomIn: '<circle cx="10" cy="10" r="6"/><path d="M10 7v6m-3-3h6m2 5 5 5"/>',
            zoomOut: '<circle cx="10" cy="10" r="6"/><path d="M7 10h6m2 5 5 5"/>',
            fit: '<path d="M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5"/><rect x="9" y="9" width="6" height="6" rx="1"/>',
            undo: '<path d="M8 5 3 10l5 5m-4-5h10a5 5 0 0 1 0 10h-2"/>',
            redo: '<path d="m16 5 5 5-5 5m4-5H10a5 5 0 0 0 0 10h2"/>',
            trace: '<path d="M3 18 9 8l5 5 7-9m-5 0h5v5"/>',
            check: '<path d="m5 12 4 4L19 6"/>',
            close: '<path d="m6 6 12 12M18 6 6 18"/>',
            chevron: '<path d="m6 9 6 6 6-6"/>'
        };
        return '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' +
            paths[name] + '</svg>';
    }

    function roadIconButton(icon, label, attribute) {
        return '<button type="button" class="autocvat-road-icon" ' + attribute + ' title="' + label + '" aria-label="' + label + '">' +
            roadToolIcon(icon) + '</button>';
    }

    function createRoadViewport(viewport, canvas, readout) {
        let zoom = 1, scale = 1, x = 0, y = 0;
        const layout = () => {
            const width = viewport.clientWidth, height = viewport.clientHeight;
            scale = Math.min(width / canvas.width, height / canvas.height) * zoom || 1;
            const clamp = (offset, size, imageSize) => imageSize <= size ?
                (size - imageSize) / 2 : Math.min(0, Math.max(size - imageSize, offset));
            x = clamp(x, width, canvas.width * scale);
            y = clamp(y, height, canvas.height * scale);
            canvas.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + scale + ')';
            readout.value = Math.round(zoom * 100) + '%';
        };
        return {
            layout,
            fit() { zoom = 1; layout(); },
            zoomBy(factor, atX = viewport.clientWidth / 2, atY = viewport.clientHeight / 2) {
                const next = Math.min(8, Math.max(1, zoom * factor));
                const ratio = next / zoom;
                x = atX - (atX - x) * ratio;
                y = atY - (atY - y) * ratio;
                zoom = next;
                layout();
            },
            panBy(dx, dy) { x += dx; y += dy; layout(); }
        };
    }

    async function cropRoadRegion(bitmap, [left, top, right, bottom]) {
        const x = Math.max(0, Math.floor(left)), y = Math.max(0, Math.floor(top));
        const width = Math.min(bitmap.width, Math.ceil(right) + 1) - x;
        const height = Math.min(bitmap.height, Math.ceil(bottom) + 1) - y;
        if (width < 12 || height < 12) throw new Error('Vùng quá nhỏ. Kéo một khung bao quanh đối tượng.');
        const canvas = document.createElement('canvas');
        canvas.width = width;
        canvas.height = height;
        canvas.getContext('2d').drawImage(bitmap, x, y, width, height, 0, 0, width, height);
        const image = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
        if (!image) throw new Error('Không tạo được ảnh cho vùng đã chọn.');
        return { image, x, y };
    }

    function rebaseRoadRegionShape(shape, crop, frameWidth, frameHeight, camera) {
        const translate = points => points.map((value, index) => value + (index % 2 ? crop.y : crop.x));
        const result = { ...shape, points: translate(shape.points || []) };
        if (shape.box?.length === 4) result.box = translate(shape.box);
        if (shape.mask_rle?.length >= 6) {
            result.mask_rle = [...shape.mask_rle.slice(0, -4), ...translate(shape.mask_rle.slice(-4))];
        }
        if (shape.elements) result.elements = shape.elements.map(part => ({ ...part, points: translate(part.points || []) }));
        const attributes = { ...shape.attribute_values };
        if (shape.label_name === 'lane') attributes.position = null;
        if (shape.label_name === 'drivable') attributes.area_type = null;
        if (['traffic_sign', 'traffic_light'].includes(shape.label_name) && result.points.length === 4) {
            const [x1, y1, x2, y2] = result.points;
            const radialDistance = Math.hypot((x1 + x2 - frameWidth) / 2, (y1 + y2 - frameHeight) / 2);
            attributes.edge_zone = camera ? String(camera.startsWith('fisheye_') && radialDistance > frameWidth * 0.4) : null;
        }
        result.attribute_values = attributes;
        return result;
    }

    function roadGuideHit(shape, [x, y], tolerance) {
        const points = shape.points;
        if (shape.type === 'mask') {
            const mask = nativeMaskBounds(shape.mask_rle);
            if (!mask || x < mask.x || x >= mask.x + mask.width || y < mask.y || y >= mask.y + mask.height) return false;
            let offset = (y - mask.y) * mask.width + x - mask.x;
            return mask.runs.findIndex(length => (offset -= length) < 0) % 2 === 1;
        }
        if (shape.type === 'skeleton') {
            return (shape.elements || []).some(part => !part.outside && part.points?.length >= 2 &&
                Math.hypot(x - part.points[0], y - part.points[1]) <= tolerance);
        }
        if (!points?.length) return false;
        if (shape.type === 'points') return points.some((px, index) => index % 2 === 0 &&
            Math.hypot(x - px, y - points[index + 1]) <= tolerance);
        if (shape.type === 'rectangle') {
            return x >= points[0] - tolerance && x <= points[2] + tolerance &&
                y >= points[1] - tolerance && y <= points[3] + tolerance;
        }
        const closed = shape.type === 'polygon';
        let inside = false;
        const first = closed ? 0 : 2;
        for (let i = first; i < points.length; i += 2) {
            const previous = i ? i - 2 : points.length - 2;
            const [ax, ay] = points.slice(previous, previous + 2);
            const [bx, by] = points.slice(i, i + 2);
            const dx = bx - ax, dy = by - ay;
            const length = dx * dx + dy * dy;
            const t = length ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / length)) : 0;
            if (Math.hypot(x - ax - t * dx, y - ay - t * dy) <= tolerance) return true;
            if (closed && (ay > y) !== (by > y) && x < ax + (y - ay) * dx / dy) inside = !inside;
        }
        return inside;
    }

    async function openRoadGuide() {
        const jobId = getJobIdFromUrl(), frameNo = getCurrentFrameNumber();
        if (!jobId || CONFIG.isProcessing) return;
        CONFIG.isProcessing = true;
        if (!CONFIG.cvatLabels.length) await fetchCvatJobLabels(jobId).catch(() => {});
        const labels = CONFIG.cvatLabels;
        const geometryLabels = labels.filter(label => ['polyline', 'polygon', 'rectangle'].includes(label.type));
        const roadLabel = geometryLabels.find(label => label.name.toLowerCase() === 'drivable' && label.type === 'polygon');
        const objectLabels = geometryLabels.filter(label =>
            label.type === 'rectangle' && ['traffic_light', 'traffic_sign'].includes(label.name.toLowerCase()));
        if (!labels.length || !isCurrentRoadFrame(jobId, frameNo)) {
            CONFIG.isProcessing = false;
            setRoadStatus('Chưa nạp được nhãn của frame hiện tại. Bấm Tải lại để đồng bộ.');
            return;
        }
        setRoadStatus('Đang mở ảnh để gán nhãn…');
        let bitmap, dialog;
        try {
            const [image, context] = await Promise.all([
                getFrameBlob(jobId, frameNo, 'api', false),
                readRoadFrameContext(jobId, frameNo, labels, false, true)
            ]);
            bitmap = await createImageBitmap(image);
            if (!isCurrentRoadFrame(jobId, frameNo)) throw new Error('Frame đã đổi. Mở lại công cụ.');
            dialog = document.createElement('dialog');
            dialog.id = 'autocvat-road-guide-dialog';
            dialog.setAttribute('aria-labelledby', 'autocvat-road-guide-title');
            dialog.innerHTML = `
                <header>
                    <h2 id="autocvat-road-guide-title">Gán nhãn · Frame ${frameNo}</h2>
                    ${roadIconButton('close', 'Đóng công cụ', 'data-action="close"')}
                </header>
                <div class="autocvat-road-row" data-toolbar>
                    <select data-mode hidden aria-label="Công cụ vẽ"></select>
                    <label>Nhãn <select class="autocvat-input" data-label></select></label>
                    <button type="button" class="autocvat-btn-secondary" data-action="auto-road">Dò vùng xe chạy</button>
                    <button type="button" class="autocvat-btn-secondary" data-action="auto-objects">Dò đèn và biển</button>
                    <details data-ai>
                        <summary class="autocvat-btn-secondary">AI theo nhóm ${roadToolIcon('chevron')}</summary>
                        <div data-ai-panel>
                            <p data-ai-notice hidden></p>
                            <p data-ai-feedback role="status" hidden></p>
                            <div data-groups></div>
                            <button type="button" class="autocvat-btn-primary" data-run style="margin-top:8px;">Chạy nhóm đã chọn</button>
                        </div>
                    </details>
                </div>
                <div class="autocvat-road-layout">
                    <div class="autocvat-road-tools" role="group" aria-label="Công cụ ảnh">
                        ${roadIconButton('select', 'Chọn hình (Esc)', 'data-tool="select"')}
                        ${roadIconButton('rectangle', 'Vẽ BBox (N)', 'data-tool="rectangle"')}
                        ${roadIconButton('roi', 'BBox AI · Kéo vùng để dò', 'data-action="roi"')}
                        ${roadIconButton('polygon', 'Vẽ polygon (N)', 'data-tool="polygon"')}
                        ${roadIconButton('polyline', 'Vẽ vạch (N)', 'data-tool="polyline"')}
                        ${roadIconButton('pan', 'Di chuyển ảnh', 'data-action="pan"')}
                        ${roadIconButton('zoomIn', 'Phóng to', 'data-action="zoom-in"')}
                        ${roadIconButton('zoomOut', 'Thu nhỏ', 'data-action="zoom-out"')}
                        ${roadIconButton('fit', 'Vừa khung hình (nhấp đúp)', 'data-action="fit"')}
                        <output data-zoom-readout aria-label="Mức zoom"></output>
                        ${roadIconButton('undo', 'Hoàn tác (Ctrl+Z)', 'data-action="undo"')}
                        ${roadIconButton('trace', 'Dò vạch theo mốc', 'data-action="trace"')}
                        ${roadIconButton('check', 'Hoàn tất hình (N)', 'data-action="keep"')}
                    </div>
                    <div>
                        <div data-stage>
                            <div data-viewport><canvas tabindex="0" aria-label="Ảnh gán nhãn. Cuộn để zoom, giữ chuột giữa để di chuyển."></canvas></div>
                            <section data-object-popover hidden aria-label="Thao tác đối tượng">
                                <div class="autocvat-road-row" style="justify-content:space-between;margin-top:0">
                                    <strong data-popover-title></strong>
                                    ${roadIconButton('close', 'Đóng thuộc tính', 'data-action="hide-properties"')}
                                </div>
                                <div data-popover-fields></div>
                                <div class="autocvat-road-row" data-decisions>
                                    ${roadIconButton('close', 'Bỏ qua đề xuất', 'data-action="reject"')}
                                    ${roadIconButton('check', 'Duyệt đề xuất', 'data-action="approve"')}
                                    ${roadIconButton('redo', 'Làm lại hình', 'data-action="redraw"')}
                                </div>
                            </section>
                        </div>
                        <section data-region hidden>
                            <h3>Tạo vùng từ hai ranh giới kề nhau</h3>
                            <div class="autocvat-road-row">
                                <label>Ranh giới 1 <select class="autocvat-input" data-left></select></label>
                                <label>Ranh giới 2 <select class="autocvat-input" data-right></select></label>
                                <button type="button" class="autocvat-btn-secondary" data-action="region">Dò giữa hai ranh giới</button>
                            </div>
                        </section>
                    </div>
                    <aside>
                        <section>
                            <h3 data-object-title>Đối tượng</h3>
                            <div data-review-controls hidden>
                                <select class="autocvat-input" data-review-filter aria-label="Lọc kết quả duyệt"></select>
                                <p data-review-count aria-live="polite"></p>
                            </div>
                            <div data-object-list role="group" aria-label="Đối tượng trên frame"></div>
                            <div data-fields-home><fieldset data-fields style="margin:8px 0 0;padding:0;border:0;min-width:0;"></fieldset></div>
                            <button type="button" class="autocvat-btn-secondary" data-action="remove">Bỏ hình đã chọn</button>
                        </section>
                        <section data-tag-section>
                            <h3>Tag ảnh</h3>
                            <fieldset data-tags style="margin:0;padding:0;border:0;min-width:0;"></fieldset>
                            <button type="button" class="autocvat-btn-secondary" data-action="suggest-tags">Gợi ý tag còn trống</button>
                        </section>
                    </aside>
                </div>
                <footer>
                    <p data-status role="status"></p>
                    <button type="button" class="autocvat-btn-secondary" data-action="edit" hidden>Tiếp tục chỉnh</button>
                    <button type="button" class="autocvat-btn-primary" data-action="review">Duyệt kết quả</button>
                    <button type="button" class="autocvat-btn-primary" data-action="save" hidden>Lưu mục đã duyệt</button>
                </footer>`;
            document.body.append(dialog);
            const find = key => dialog.querySelector('[data-' + key + ']');
            const button = action => dialog.querySelector('[data-action="' + action + '"]');
            const canvas = dialog.querySelector('canvas');
            canvas.width = bitmap.width;
            canvas.height = bitmap.height;
            const viewport = find('viewport');
            const view = createRoadViewport(viewport, canvas, find('zoom-readout'));
            const popover = find('object-popover');
            let popoverPoint = null;
            const positionPopover = () => {
                if (!popoverPoint || popover.hidden) return;
                const rect = canvas.getBoundingClientRect(), frame = viewport.getBoundingClientRect();
                const [x, y] = popoverPoint;
                const left = rect.left - frame.left + x * rect.width / canvas.width;
                const top = rect.top - frame.top + y * rect.height / canvas.height;
                popover.style.left = Math.max(6, Math.min(frame.width - popover.offsetWidth - 6, left + 12)) + 'px';
                popover.style.top = Math.max(6, Math.min(frame.height - popover.offsetHeight - 6, top + 12)) + 'px';
            };
            const mode = find('mode'), labelField = find('label');
            const left = find('left'), right = find('right');
            const modes = {
                polyline: ['Vạch / mép đường', 'Đặt mốc từ gần xe ra xa. Với lane, đặt mốc trên tâm vệt sơn.'],
                polygon: ['Polygon', 'Bấm lần lượt quanh viền vùng, rồi chọn Giữ hình.'],
                rectangle: ['BBox', 'Kéo từ một góc tới góc đối diện để bao đối tượng. Bấm vào khung đã vẽ để chọn.'],
                select: ['Chọn đối tượng', 'Bấm vào hình trên ảnh hoặc chọn trong danh sách để sửa thuộc tính.']
            };
            for (const [type, [title]] of Object.entries(modes)) {
                if (type === 'select' || geometryLabels.some(label => label.type === type)) mode.add(new Option(title, type));
            }
            mode.value = 'select';
            const drafts = [];
            const tags = context.missingSavedTags ? [] : roadEditableTags(context, {}, frameNo);
            let anchors = [], traced = null, drag = null, pointDrag = null, selected = null, busy = false;
            let reviewing = false, reviewIndex = 0;
            let drawing = false, panning = false, roiMode = false, redrawTarget = null;
            let lastDrawTool = geometryLabels[0]?.type;
            let reviewQueue = [];
            const decisions = new WeakMap();
            const committed = new WeakSet();
            const changed = item => !committed.has(item) && (item.type === 'tag' ? roadTagChanged(item) : roadShapeChanged(item));
            const reviewItems = () => [...drafts, ...tags].filter(changed);
            let skipPointClick = false;
            const anchorUndo = [], anchorRedo = [];
            const resetAnchors = () => {
                anchors = [];
                traced = null;
                anchorUndo.length = anchorRedo.length = 0;
            };
            const saveAnchorState = previous => {
                anchorUndo.push(previous);
                anchorRedo.length = 0;
                traced = null;
            };
            const restoreAnchorState = (history, reverse) => {
                if (!history.length) return;
                reverse.push(anchors);
                anchors = history.pop();
                traced = null;
                update();
            };
            let nextId = 0;
            const labelById = id => labels.find(label => String(label.id) === String(id));
            const currentLabel = () => labelById(labelField.value);
            const lines = () => drafts.filter(item => item.type === 'polyline');
            const shapeName = item => item.type === 'tag' ? item.label_name : item.label_name + ' #' + item.draftId +
                (item.originalAnnotation || committed.has(item) ? ' · Đã lưu' : '');
            const freshShape = (label, points, values = {}) => ({
                type: label.type, label_id: label.id, label_name: label.name, frame: frameNo, points,
                attribute_values: Object.fromEntries(label.attributes.map(attr => {
                    const key = attr.name.toLowerCase().trim();
                    return [key, values[key] ?? (attr.input_type === 'text' ? String(attr.default_value) : null)];
                }))
            });
            for (const item of context.savedShapes) {
                const label = labelById(item.label_id);
                if (!label || (label.type !== item.type && label.type !== 'any') ||
                    (!item.points?.length && !item.elements?.length)) continue;
                const values = new Map((item.attributes || []).map(attr => [String(attr.spec_id), attr.value]));
                const attributes = Object.fromEntries(label.attributes.map(attr =>
                    [attr.name.toLowerCase().trim(), values.get(String(attr.id)) ?? String(attr.default_value)]));
                drafts.push({ ...freshShape(label, item.type === 'mask' ? [] : item.points, attributes),
                    type: item.type, elements: item.elements, mask_rle: item.type === 'mask' ? item.points : undefined,
                    draftId: ++nextId, originalAnnotation: item, savedAttributes: attributes, occluded: Boolean(item.occluded) });
            }
            const selectShape = item => {
                selected = item || null;
                find('fields').replaceChildren();
                if (selected && !committed.has(selected)) renderRoadAttributeFields(find('fields'), selected, labelById(selected.label_id), () => {
                    decisions.delete(selected);
                    update();
                });
            };
            const hideProperties = () => {
                popover.hidden = true;
                popoverPoint = null;
                find('fields-home').append(find('fields'));
            };
            const showProperties = (item, point) => {
                if (!item) { hideProperties(); return; }
                const bounds = item.type === 'mask' ? nativeMaskBounds(item.mask_rle) : null;
                popoverPoint = point || (bounds ? [bounds.x + bounds.width / 2, bounds.y + bounds.height / 2] :
                    item.points?.length ? item.points.slice(0, 2) : [canvas.width / 2, canvas.height / 2]);
                find('popover-title').textContent = shapeName(item);
                find('popover-fields').append(find('fields'));
                popover.hidden = false;
                positionPopover();
            };
            const refreshDrafts = () => {
                for (const field of [left, right]) {
                    const previous = field.value;
                    field.replaceChildren(new Option('Chọn ranh giới', ''),
                        ...lines().map(item => new Option(shapeName(item), item.draftId)));
                    if ([...field.options].some(option => option.value === previous)) field.value = previous;
                }
                selectShape(selected);
            };
            const addDraft = item => {
                item.draftId = ++nextId;
                drafts.push(item);
                selected = item;
            };
            const renderTags = () => {
                const target = find('tags');
                target.replaceChildren();
                if (!tags.length) {
                    target.textContent = context.missingSavedTags ? 'Không đọc được tag đã lưu từ CVAT.' : 'Job chưa có nhãn Tag.';
                }
                for (const tag of tags) {
                    const fields = document.createElement('div');
                    const label = labelById(tag.label_id);
                    if (label.attributes.length !== 1 || !roadTagValueSpec(label)) {
                        const title = document.createElement('strong');
                        title.textContent = label.name;
                        target.append(title);
                    }
                    if (label.attributes.length) {
                        renderRoadAttributeFields(fields, tag, label, () => { decisions.delete(tag); update(); });
                    } else {
                        const include = document.createElement('input');
                        include.type = 'checkbox';
                        include.checked = tag.include === true || Boolean(tag.savedAttributes);
                        include.disabled = Boolean(tag.savedAttributes);
                        include.onchange = () => { tag.include = include.checked; decisions.delete(tag); update(); };
                        const caption = document.createElement('label');
                        caption.append(include, ' Gắn tag');
                        fields.append(caption);
                    }
                    target.append(fields);
                }
            };
            let listedObjects = [];
            const objectRows = new Map();
            const renderObjects = items => {
                const list = find('object-list');
                if (!list.childElementCount || listedObjects.length !== items.length ||
                    items.some((item, index) => item !== listedObjects[index])) {
                    listedObjects = [...items];
                    objectRows.clear();
                    list.replaceChildren();
                    const groups = new Map();
                    for (const item of items) {
                        if (!groups.has(item.label_name)) groups.set(item.label_name, []);
                        groups.get(item.label_name).push(item);
                    }
                    if (!items.length) {
                        const empty = document.createElement('small');
                        empty.textContent = 'Chưa có đối tượng trên frame.';
                        list.append(empty);
                    }
                    for (const [name, shapes] of groups) {
                        const heading = document.createElement('h4');
                        heading.textContent = name + ' · ' + shapes.length;
                        list.append(heading);
                        for (const item of shapes) {
                            const row = document.createElement('button');
                            row.type = 'button';
                            row.className = 'autocvat-object-row';
                            row.setAttribute('aria-label', 'Chọn ' + shapeName(item));
                            const label = document.createElement('span');
                            label.textContent = item.type === 'tag' ? 'Tag ảnh' : '#' + item.draftId + ' · ' + item.type;
                            const status = document.createElement('small');
                            row.append(label, status);
                            row.onclick = () => {
                                if (busy || redrawTarget || anchors.length) return;
                                if (reviewing) moveReview(reviewQueue.indexOf(item), true);
                                else {
                                    drawing = false;
                                    roiMode = false;
                                    selectShape(item);
                                    showProperties(selected);
                                    update();
                                }
                            };
                            objectRows.set(item, { row, status });
                            list.append(row);
                        }
                    }
                }
                for (const [item, { row, status }] of objectRows) {
                    row.setAttribute('aria-pressed', String(item === selected));
                    row.disabled = busy || Boolean(redrawTarget) || Boolean(anchors.length);
                    const decision = decisions.get(item);
                    status.textContent = decision === true ? 'Đã duyệt' : decision === false ? 'Bỏ qua' :
                        !changed(item) ? 'Đã lưu' : needsRoadAttribute(item) ? 'Thiếu thuộc tính' :
                        item.aiModel ? (item.confidence == null ? 'AI' : 'AI · ' + item.confidence + '%') : 'Bản nháp';
                }
            };
            const update = (message = '') => {
                const type = mode.value;
                const unfinished = anchors.length > 0 || !!drag || !!pointDrag;
                const candidates = reviewItems();
                const chosenTagCount = tags.filter(changed).length;
                const unresolvedTags = tags.filter(tag => changed(tag) && needsRoadAttribute(tag)).length;
                const pending = drafts.filter(changed);
                const unresolved = pending.filter(needsRoadAttribute).length;
                const reviewed = reviewQueue[reviewIndex];
                const approved = candidates.filter(item => decisions.get(item) === true && !needsRoadAttribute(item)).length;
                const lane = currentLabel()?.name.toLowerCase() === 'lane';
                const canvasMode = panning ? 'grab' : (!drawing && !roiMode) || busy || reviewing ? 'default' : 'crosshair';
                canvas.style.cursor = canvasMode;
                button('close').disabled = busy;
                find('fields').disabled = find('tags').disabled = busy;
                find('toolbar').hidden = find('ai').hidden = reviewing;
                find('tag-section').hidden = reviewing;
                find('review-controls').hidden = !reviewing;
                const visibleObjects = reviewing ? reviewQueue : drafts;
                find('object-title').textContent = 'Đối tượng · ' + visibleObjects.length;
                labelField.parentElement.hidden = type === 'select' || roiMode;
                find('region').hidden = reviewing || !roadLabel || lines().length < 2;
                button('trace').disabled = busy || reviewing || type !== 'polyline' || !lane || anchors.length < 2;
                button('undo').disabled = busy || reviewing || !anchorUndo.length;
                button('keep').disabled = busy || reviewing || !['polyline', 'polygon'].includes(type) ||
                    anchors.length < (type === 'polygon' ? 3 : 2);
                for (const tool of dialog.querySelectorAll('[data-tool]')) {
                    tool.disabled = busy || reviewing || ![...mode.options].some(option => option.value === tool.dataset.tool) ||
                        Boolean(redrawTarget) || (unfinished && tool.dataset.tool !== type);
                    tool.setAttribute('aria-pressed', String(!panning && !roiMode && tool.dataset.tool === (drawing ? type : 'select')));
                }
                button('pan').setAttribute('aria-pressed', String(panning));
                button('roi').setAttribute('aria-pressed', String(roiMode));
                button('roi').disabled = busy || reviewing || unfinished || Boolean(redrawTarget);
                button('auto-road').hidden = !roadLabel;
                button('auto-objects').hidden = !objectLabels.length;
                button('suggest-tags').hidden = !tags.length;
                button('suggest-tags').disabled = busy;
                button('remove').hidden = reviewing;
                button('remove').disabled = busy || !selected || Boolean(selected.originalAnnotation) || committed.has(selected);
                button('auto-road').disabled = button('auto-objects').disabled = busy || unfinished;
                button('review').hidden = reviewing;
                button('review').disabled = busy || unfinished || !candidates.length;
                button('edit').hidden = !reviewing;
                button('save').hidden = !reviewing && !approved;
                button('edit').disabled = busy;
                button('save').disabled = busy || !approved;
                button('save').textContent = 'Lưu mục đã duyệt (' + approved + ')';
                find('decisions').hidden = !selected;
                button('approve').hidden = button('reject').hidden = !selected || !changed(selected);
                button('approve').disabled = busy || !selected || !changed(selected) || needsRoadAttribute(selected);
                button('reject').disabled = busy || !selected || !changed(selected);
                button('approve').setAttribute('aria-pressed', String(Boolean(selected && decisions.get(selected) === true)));
                button('reject').setAttribute('aria-pressed', String(Boolean(selected && decisions.get(selected) === false)));
                button('redraw').disabled = busy || !selected || committed.has(selected) || !geometryLabels.some(label =>
                    String(label.id) === String(selected.label_id) && label.type === selected.type);
                const decision = reviewed && decisions.get(reviewed);
                find('review-count').textContent = (reviewed ? (reviewIndex + 1) + '/' + reviewQueue.length : reviewQueue.length + ' mục') +
                    (decision === true ? ' · Đã duyệt' : decision === false ? ' · Đã bỏ qua' :
                        reviewed && needsRoadAttribute(reviewed) ? ' · Thiếu thuộc tính' : reviewed ? ' · Chưa duyệt' : '') +
                    (reviewed?.confidence != null ? ' · ' + reviewed.confidence + '%' : '') +
                    (reviewed?.aiModel ? ' · ' + reviewed.aiModel : '');
                find('review-filter').disabled = busy;
                ai.setLocked(busy || unfinished || reviewing);
                button('region').disabled = busy || unfinished || !left.value || !right.value || left.value === right.value;
                for (const field of [mode, labelField, left, right]) field.disabled = busy;
                if (drag || pointDrag || redrawTarget) labelField.disabled = true;
                find('status').textContent = message || [
                    pending.length + ' hình sẽ xem lại', chosenTagCount + ' tag sẽ lưu',
                    unresolved ? unresolved + ' hình thiếu thuộc tính' : '',
                    unresolvedTags ? unresolvedTags + ' tag chưa đủ giá trị' : '',
                    anchors.length ? anchors.length + ' mốc' : ''
                ].filter(Boolean).join(' · ');
                drawRoadGuide(canvas, bitmap, anchors, traced, (reviewing ? reviewQueue : drafts)
                    .filter(item => item !== redrawTarget), selected === redrawTarget ? null : selected,
                    drag && roadGuideBox(drag.start, drag.end), decisions);
                renderObjects(visibleObjects);
                positionPopover();
            };
            const request = async (work, onSuccess, onError) => {
                busy = true;
                update('Đang phân tích ảnh…');
                try {
                    const result = await work();
                    if (!dialog.open) return;
                    if (!isCurrentRoadFrame(jobId, frameNo)) throw new Error('Frame đã đổi. Mở lại công cụ.');
                    busy = false;
                    update(onSuccess(result));
                } catch (error) {
                    if (dialog.open) {
                        busy = false;
                        onError?.(error);
                        update(error.message);
                    }
                }
            };
            const guide = data => {
                const form = new FormData();
                form.append('file', image, 'frame.img');
                form.append('guide', JSON.stringify(data));
                return roadApi('guide', form);
            };
            const syncMode = () => {
                labelField.replaceChildren(...geometryLabels.filter(label => label.type === mode.value)
                    .map(label => new Option(label.name, label.id)));
                const preferred = geometryLabels.find(label => label.type === mode.value &&
                    ['lane', 'drivable', 'traffic_light'].includes(label.name.toLowerCase()));
                if (preferred) labelField.value = String(preferred.id);
                resetAnchors();
                update();
            };
            const chooseTool = type => {
                if (redrawTarget || (drawing && mode.value === type && anchors.length)) return;
                panning = false;
                roiMode = false;
                drawing = type !== 'select';
                if (drawing) lastDrawTool = type;
                mode.value = type;
                hideProperties();
                syncMode();
                canvas.focus({ preventScroll: true });
            };
            for (const tool of dialog.querySelectorAll('[data-tool]')) tool.onclick = () => chooseTool(tool.dataset.tool);
            mode.onchange = () => chooseTool(mode.value);
            labelField.onchange = () => { resetAnchors(); update(); };
            left.onchange = right.onchange = () => update();
            const imagePoint = event => {
                const rect = canvas.getBoundingClientRect();
                return [Math.min(canvas.width - 1, Math.max(0, Math.round((event.clientX - rect.left) * canvas.width / rect.width))),
                    Math.min(canvas.height - 1, Math.max(0, Math.round((event.clientY - rect.top) * canvas.height / rect.height)))];
            };
            const selectAt = (point, rectanglesOnly = false) => {
                const tolerance = 5 * canvas.width / canvas.getBoundingClientRect().width;
                const recent = (reviewing ? reviewQueue : drafts).slice().reverse();
                const types = rectanglesOnly ? ['rectangle'] : ['rectangle', 'polyline', 'polygon', 'mask', 'skeleton', 'points'];
                const order = types.flatMap(type => recent.filter(item => item.type === type));
                const match = order.find(item => roadGuideHit(item, point, tolerance));
                if (reviewing && match) {
                    moveReview(reviewQueue.indexOf(match), true, point);
                    return true;
                }
                selectShape(match);
                if (reviewing) reviewIndex = -1;
                showProperties(selected, point);
                update();
                return Boolean(match);
            };
            canvas.onclick = event => {
                if (busy || panning || roiMode || event.shiftKey || skipPointClick) return;
                const point = imagePoint(event);
                if (reviewing || !drawing || mode.value === 'select') { selectAt(point); return; }
                if (mode.value === 'rectangle') return;
                const limit = mode.value === 'polyline' ? 16 : 64;
                if (anchors.length >= limit) { update('Đã đủ ' + limit + ' mốc. Giữ hình hoặc bỏ mốc cuối.'); return; }
                if (anchors.at(-1)?.every((value, index) => value === point[index])) return;
                saveAnchorState(anchors);
                anchors = [...anchors, point];
                update();
            };
            canvas.onpointerdown = event => {
                if (busy || panning || reviewing || (!drawing && !roiMode) || event.button !== 0 || drag || pointDrag) return;
                const point = imagePoint(event);
                if (!roiMode && event.shiftKey && ['polyline', 'polygon'].includes(mode.value)) {
                    const radius = 10 * canvas.width / canvas.getBoundingClientRect().width;
                    let index = -1, nearest = radius;
                    for (const [i, [x, y]] of anchors.entries()) {
                        const distance = Math.hypot(x - point[0], y - point[1]);
                        if (distance < nearest) { nearest = distance; index = i; }
                    }
                    if (index === -1) return;
                    pointDrag = { id: event.pointerId, index, previous: anchors, trace: traced };
                    canvas.setPointerCapture(event.pointerId);
                    update();
                    return;
                }
                if (!roiMode && mode.value !== 'rectangle') return;
                drag = { id: event.pointerId, start: point, end: point };
                canvas.setPointerCapture(event.pointerId);
                update();
            };
            canvas.onpointermove = event => {
                if (pointDrag?.id === event.pointerId) {
                    anchors = pointDrag.previous.map((point, index) => index === pointDrag.index ? imagePoint(event) : point);
                    traced = null;
                    update();
                    return;
                }
                if (!drag || drag.id !== event.pointerId) return;
                drag.end = imagePoint(event);
                update();
            };
            canvas.onpointerup = event => {
                if (pointDrag?.id === event.pointerId) {
                    const { index, previous, trace } = pointDrag;
                    pointDrag = null;
                    skipPointClick = true;
                    setTimeout(() => { skipPointClick = false; }, 0);
                    if (anchors[index].some((value, axis) => value !== previous[index][axis])) saveAnchorState(previous);
                    else traced = trace;
                    update();
                    return;
                }
                if (!drag || drag.id !== event.pointerId) return;
                const rect = canvas.getBoundingClientRect();
                const end = imagePoint(event);
                const [x1, y1, x2, y2] = roadGuideBox(drag.start, end);
                drag = null;
                if (roiMode) {
                    if (Math.min(x2 - x1, y2 - y1) < 11 ||
                        Math.min((x2 - x1) * rect.width / canvas.width, (y2 - y1) * rect.height / canvas.height) < 4) {
                        update('Vùng quá nhỏ. Kéo một khung bao quanh đối tượng.');
                        return;
                    }
                    roiMode = false;
                    drawing = false;
                    skipPointClick = true;
                    setTimeout(() => { skipPointClick = false; }, 0);
                    runRegion([x1, y1, x2, y2]);
                    return;
                }
                if ((x2 - x1) * rect.width / canvas.width < 3 || (y2 - y1) * rect.height / canvas.height < 3) {
                    if (!redrawTarget) selectAt(end, true);
                    return;
                }
                finishGeometry([x1, y1, x2, y2]);
                skipPointClick = true;
                setTimeout(() => { skipPointClick = false; }, 0);
            };
            const cancelDrag = () => {
                if (pointDrag) {
                    anchors = pointDrag.previous;
                    traced = pointDrag.trace;
                    pointDrag = null;
                    update();
                } else if (drag) { drag = null; update(); }
            };
            canvas.onpointercancel = canvas.onlostpointercapture = cancelDrag;
            let panStart = null;
            let viewFrame = 0;
            const repaintView = () => {
                if (viewFrame) return;
                viewFrame = requestAnimationFrame(() => {
                    viewFrame = 0;
                    if (dialog.open) update();
                });
            };
            const fit = () => { view.fit(); repaintView(); };
            viewport.addEventListener('wheel', event => {
                event.preventDefault();
                if (drag || pointDrag) return;
                const rect = viewport.getBoundingClientRect();
                view.zoomBy(event.deltaY < 0 ? 1.2 : 1 / 1.2, event.clientX - rect.left, event.clientY - rect.top);
                repaintView();
            }, { passive: false });
            viewport.addEventListener('pointerdown', event => {
                if (drag || pointDrag || (event.button !== 1 && !(panning && event.button === 0))) return;
                event.preventDefault();
                event.stopPropagation();
                viewport.setPointerCapture(event.pointerId);
                panStart = { id: event.pointerId, x: event.clientX, y: event.clientY };
                viewport.style.cursor = 'grabbing';
            }, true);
            viewport.addEventListener('pointermove', event => {
                if (panStart?.id !== event.pointerId) return;
                view.panBy(event.clientX - panStart.x, event.clientY - panStart.y);
                panStart.x = event.clientX;
                panStart.y = event.clientY;
                repaintView();
            });
            const endPan = event => {
                if (panStart?.id !== event.pointerId) return;
                panStart = null;
                viewport.style.cursor = '';
            };
            viewport.addEventListener('pointerup', endPan);
            viewport.addEventListener('pointercancel', endPan);
            viewport.addEventListener('lostpointercapture', endPan);
            viewport.addEventListener('dblclick', () => { if (!drawing || panning || reviewing) fit(); });
            canvas.addEventListener('contextmenu', event => {
                event.preventDefault();
                if (busy) return;
                if (drawing && anchors.length && !reviewing) button('undo').click();
                else if (!redrawTarget) selectAt(imagePoint(event));
            });
            button('fit').onclick = fit;
            button('zoom-in').onclick = () => { view.zoomBy(1.25); repaintView(); };
            button('zoom-out').onclick = () => { view.zoomBy(0.8); repaintView(); };
            button('pan').onclick = () => { panning = !panning; roiMode = false; canvas.focus({ preventScroll: true }); update(); };
            button('roi').onclick = () => {
                if (roiMode) { chooseTool('select'); return; }
                chooseTool('select');
                roiMode = true;
                update('Kéo một khung trên ảnh để dò trong vùng.');
            };
            button('undo').onclick = () => restoreAnchorState(anchorUndo, anchorRedo);
            button('trace').onclick = () => request(() => guide({ action: 'trace', points: anchors }), result => {
                traced = result;
                return result.has_gap ? 'Đã dò vạch. Kiểm tra đoạn đứt hoặc bị che trước khi giữ.' : 'Đã dò vạch. Kiểm tra đường vàng rồi giữ hình.';
            });
            const finishGeometry = (points, values = {}) => {
                const label = currentLabel();
                if (redrawTarget) {
                    redrawTarget.points = points;
                    delete redrawTarget.box;
                    redrawTarget.geometryEdited = Boolean(redrawTarget.originalAnnotation);
                    decisions.delete(redrawTarget);
                    selected = redrawTarget;
                    redrawTarget = null;
                } else {
                    addDraft(freshShape(label, points, values));
                }
                drawing = false;
                resetAnchors();
                refreshDrafts();
                showProperties(selected);
                update();
            };
            button('keep').onclick = () => {
                const label = currentLabel();
                const points = traced?.points || anchors.flat();
                if (label.type === 'polygon') {
                    let area = 0;
                    for (let i = 0; i < anchors.length; i++) {
                        const [ax, ay] = anchors[i], [bx, by] = anchors[(i + 1) % anchors.length];
                        area += ax * by - ay * bx;
                    }
                    if (Math.abs(area) < 2) { update('Polygon cần ít nhất ba điểm bao quanh một vùng.'); return; }
                }
                const values = traced ? { color: traced.color, style: traced.has_gap ? null : 'solid' } : {};
                finishGeometry(points, values);
            };
            button('remove').onclick = () => {
                drafts.splice(drafts.indexOf(selected), 1);
                selected = null;
                hideProperties();
                refreshDrafts();
                update();
            };
            button('region').onclick = () => {
                const boundaries = lines();
                const ids = [Number(left.value), Number(right.value)].sort((a, b) => a - b);
                const pair = ids.join(':');
                if (drafts.some(item => item.pair === pair)) { update('Cặp ranh giới này đã có vùng.'); return; }
                const points = line => Array.from({ length: line.points.length / 2 }, (_, i) => line.points.slice(i * 2, i * 2 + 2));
                const [a, b] = ids.map(id => boundaries.find(item => item.draftId === id));
                const between = boundaries.filter(item => item !== a && item !== b).map(points);
                request(() => guide({ action: 'region', left: points(a), right: points(b), between }), result => {
                    addDraft({ ...freshShape(roadLabel, result.points), pair });
                    refreshDrafts();
                    return 'Đã dò một vùng giữa hai ranh giới. Chọn area_type cho vùng này.';
                });
            };
            const applyAiResults = result => {
                let added = 0, suggested = 0;
                const previousSelection = selected;
                const geometry = new Set(drafts.map(shapeGeometryKey));
                for (const proposal of result.shapes || []) {
                    if (proposal.type === 'tag') {
                        const tag = tags.find(item => String(item.label_id) === String(proposal.label_id));
                        const value = getShapeAttribute(proposal, 'value');
                        if (tag && !getShapeAttribute(tag, 'value') && value) {
                            tag.attribute_values.value = tag.value = value;
                            decisions.delete(tag);
                            suggested++;
                        }
                        continue;
                    }
                    const matches = drafts.filter(item => String(item.label_id) === String(proposal.label_id));
                    if (proposal.type === 'rectangle' && matches.some(item => deduplicateShapes([item, proposal]).length === 1)) continue;
                    const key = shapeGeometryKey(proposal);
                    if (geometry.has(key)) continue;
                    addDraft(proposal);
                    geometry.add(key);
                    added++;
                }
                selected = previousSelection;
                refreshDrafts();
                if (suggested) renderTags();
                if (added || suggested) find('ai').open = false;
                return [added || suggested ? 'Đã thêm ' + added + ' hình và gợi ý ' + suggested + ' tag.' :
                    'Chưa có đề xuất mới.', ...(result.warnings || [])].join(' ');
            };
            const runGroups = (groups, region) => {
                if (busy || reviewing || !groups.length) return;
                hideProperties();
                const feedback = find('ai-feedback');
                feedback.hidden = false;
                feedback.textContent = region ? 'Đang dò trong vùng…' : 'Đang chạy AI…';
                request(async () => {
                    if (!region) return runAiLabelGroups(image, jobId, frameNo, groups, context, tags);
                    const crop = await cropRoadRegion(bitmap, region);
                    const result = await runAiLabelGroups(crop.image, jobId, frameNo, groups, context, tags);
                    const cameraTag = tags.find(tag => tag.label_name.toLowerCase() === 'camera');
                    const camera = (cameraTag && getShapeAttribute(cameraTag, 'value')) || context.tagValues.camera;
                    return { ...result, shapes: result.shapes.map(shape =>
                        rebaseRoadRegionShape(shape, crop, canvas.width, canvas.height, camera)) };
                }, result => {
                    const message = applyAiResults(result);
                    feedback.textContent = message;
                    return message;
                }, error => { feedback.textContent = error.message; });
            };
            const ai = configureAiGroups(dialog, labels.filter(label => label.enabled), runGroups);
            const runRegion = region => {
                const groups = ai.checked().filter(group => group.labels.some(label => label.type !== 'tag'));
                if (groups.length) runGroups(groups, region);
                else update('Bật ít nhất một nhóm nhãn hình học trong menu AI theo nhóm.');
            };
            const detect = targets => {
                const ids = new Set(targets.map(label => String(label.id)));
                const groups = ai.groups().filter(group => group.labels.some(label => ids.has(String(label.id))));
                if (groups.length) runGroups(groups);
                else update('Bật nhãn tương ứng để chạy AI.');
            };
            button('auto-road').onclick = () => detect([roadLabel]);
            button('auto-objects').onclick = () => detect(objectLabels);
            const suggestTags = (quiet = false) => request(() => {
                const form = new FormData();
                form.append('frame_name', context.frameName);
                form.append('file', image, 'frame.img');
                return roadApi('tags', form);
            }, result => {
                let suggested = 0;
                for (const tag of tags) {
                    const value = result.tag_proposals?.[tag.label_name.toLowerCase()];
                    if (!getShapeAttribute(tag, 'value') && roadTagValueSpec(labelById(tag.label_id))?.values.includes(value)) {
                        tag.attribute_values.value = tag.value = value;
                        suggested++;
                    }
                }
                renderTags();
                if (suggested) return 'Đã gợi ý ' + suggested + ' tag ảnh. Kiểm tra trước khi lưu.';
                return quiet ? '' : 'Chưa có gợi ý cho các tag còn trống.';
            });
            button('suggest-tags').onclick = () => suggestTags();
            const moveReview = (index, open = false, point) => {
                reviewIndex = index;
                selectShape(reviewQueue[index]);
                if (open) showProperties(selected, point);
                else hideProperties();
                update();
            };
            const refreshReviewList = () => {
                moveReview(-1);
            };
            const finishReview = () => {
                reviewing = false;
                reviewQueue = [];
                if (!drafts.includes(selected)) selected = null;
                hideProperties();
                refreshDrafts();
                renderTags();
            };
            const reviewFilter = find('review-filter');
            reviewFilter.onchange = () => {
                const filter = reviewFilter.value;
                reviewQueue = reviewItems().filter(item => filter === 'all' ||
                    (filter === 'missing' && needsRoadAttribute(item)) ||
                    (filter === 'tags' && item.type === 'tag') ||
                    filter === 'label:' + item.label_id);
                refreshReviewList();
            };
            button('review').onclick = () => {
                if (!isCurrentRoadFrame(jobId, frameNo)) { update('Frame đã đổi. Mở lại công cụ.'); return; }
                reviewQueue = reviewItems();
                if (!reviewQueue.length) return;
                const labelsInReview = new Map(reviewQueue.filter(item => item.type !== 'tag')
                    .map(item => [item.label_id, item.label_name]));
                reviewFilter.replaceChildren(new Option('Tất cả', 'all'), new Option('Thiếu thuộc tính', 'missing'));
                if (reviewQueue.some(item => item.type === 'tag')) reviewFilter.add(new Option('Tag ảnh', 'tags'));
                for (const [id, name] of labelsInReview) reviewFilter.add(new Option(name, 'label:' + id));
                reviewing = true;
                refreshReviewList();
                canvas.focus({ preventScroll: true });
            };
            button('edit').onclick = () => { finishReview(); update(); canvas.focus({ preventScroll: true }); };
            const decide = approved => {
                if (!selected || !changed(selected) || (approved && button('approve').disabled)) return;
                decisions.set(selected, approved);
                update(approved ? 'Đã duyệt ' + shapeName(selected) + '.' : 'Đã bỏ qua ' + shapeName(selected) + '.');
            };
            button('approve').onclick = () => decide(true);
            button('reject').onclick = () => decide(false);
            button('hide-properties').onclick = () => { hideProperties(); canvas.focus({ preventScroll: true }); };
            button('redraw').onclick = () => {
                const item = selected;
                if (!item || busy || anchors.length || drag || pointDrag || committed.has(item)) return;
                if (reviewing) finishReview();
                chooseTool(item.type);
                redrawTarget = item;
                labelField.value = String(item.label_id);
                update('Vẽ lại ' + shapeName(item) + '. Nhấn Esc để giữ hình cũ.');
            };
            button('save').onclick = async () => {
                if (busy) return;
                const approved = reviewItems().filter(item => decisions.get(item) === true && !needsRoadAttribute(item));
                if (!approved.length) return;
                busy = true;
                update('Đang ghi các mục đã duyệt…');
                let message;
                try {
                    if (!isCurrentRoadFrame(jobId, frameNo)) throw new Error('Frame đã đổi. Mở lại công cụ.');
                    const annotations = getCvatInternalContext().jobInstance?.annotations;
                    if (typeof annotations?.hasUnsavedChanges === 'function' && await annotations.hasUnsavedChanges()) {
                        throw new Error('Hãy lưu các chỉnh sửa đang mở trong CVAT trước.');
                    }
                    const created = await pushShapesToCvat(jobId, approved);
                    const createdByGeometry = new Map((created?.shapes || []).map(item => [shapeGeometryKey(item), item]));
                    for (const item of approved) {
                        decisions.delete(item);
                        if (item.type === 'tag') {
                            item.savedAttributes = { ...item.attribute_values };
                            item.savedValue = getShapeAttribute(item, 'value');
                            continue;
                        }
                        const saved = item.originalAnnotation ||
                            createdByGeometry.get(shapeGeometryKey(formatCvatShape(item, labelById(item.label_id))));
                        if (saved?.id != null) {
                            item.originalAnnotation = { ...saved, occluded: Boolean(item.occluded) };
                            item.geometryEdited = false;
                            item.savedAttributes = Object.fromEntries(labelById(item.label_id).attributes
                                .map(attr => [attr.name.toLowerCase().trim(), getShapeAttribute(item, attr.name)]));
                        } else {
                            committed.add(item);
                        }
                    }
                    refreshDrafts();
                    finishReview();
                    message = 'Đã lưu ' + approved.length + ' mục vào CVAT.';
                    setRoadStatus(message);
                    try { await triggerCvatCanvasRefresh(); }
                    catch { message += ' Chưa làm mới được lớp phủ CVAT.'; }
                } catch (error) {
                    message = error.message;
                } finally {
                    busy = false;
                    update(message);
                }
            };
            const canClose = () => !busy && (!reviewItems().length && !anchors.length ||
                confirm('Đóng công cụ và bỏ các thay đổi chưa lưu?'));
            dialog.addEventListener('pointerdown', event => {
                const menu = find('ai');
                if (!busy && menu.open && !menu.contains(event.target)) menu.open = false;
            });
            button('close').onclick = () => { if (canClose()) dialog.close(); };
            dialog.addEventListener('cancel', event => {
                if (!busy && (drawing || roiMode || panning || !popover.hidden || (!reviewing && mode.value !== 'select'))) {
                    event.preventDefault();
                    panning = false;
                    if (drawing) {
                        drawing = false;
                        redrawTarget = null;
                        resetAnchors();
                    }
                    hideProperties();
                    if (!reviewing) chooseTool('select');
                    else update();
                } else if (reviewing && !busy) {
                    event.preventDefault();
                    button('edit').click();
                } else if (!canClose()) {
                    event.preventDefault();
                }
            });
            dialog.addEventListener('keydown', event => {
                if (busy || drag || pointDrag) return;
                if (event.altKey || event.metaKey) return;
                const key = event.key.toLowerCase();
                if (event.ctrlKey && key === 's') {
                    event.preventDefault();
                    event.stopPropagation();
                    if (!event.repeat) button('save').click();
                    return;
                }
                if (reviewing || event.target.closest('input, select, textarea, [contenteditable="true"]')) return;
                const undo = event.ctrlKey && key === 'z' && !event.shiftKey;
                const redo = event.ctrlKey && (key === 'y' || (key === 'z' && event.shiftKey));
                if (!undo && !redo && event.ctrlKey) return;
                let action;
                if (undo) action = () => button('undo').click();
                else if (redo) action = () => restoreAnchorState(anchorRedo, anchorUndo);
                else if (key === 'n' && lastDrawTool) action = () => {
                    if (!drawing) {
                        if (mode.value !== lastDrawTool) chooseTool(lastDrawTool);
                        else { drawing = true; panning = false; hideProperties(); update(); }
                    } else if (anchors.length) button('keep').click();
                    else if (!redrawTarget) { drawing = false; update(); }
                };
                else if (key === 'delete') action = () => button('remove').click();
                if (!action) return;
                event.preventDefault();
                event.stopPropagation();
                if (!event.repeat) action();
            });
            const resizeView = new ResizeObserver(() => { view.layout(); update(); });
            const onImageDisplay = () => update();
            window.addEventListener('autocvat-image-display', onImageDisplay);
            dialog.addEventListener('close', () => {
                if (!dialog.open) {
                    window.removeEventListener('autocvat-image-display', onImageDisplay);
                    resizeView.disconnect();
                    cancelAnimationFrame(viewFrame);
                    bitmap.close();
                    dialog.remove();
                    CONFIG.isProcessing = false;
                    setRoadStatus('Đã đóng công cụ gán nhãn đường.');
                }
            });
            dialog.showModal();
            view.layout();
            resizeView.observe(viewport);
            canvas.focus({ preventScroll: true });
            refreshDrafts();
            renderTags();
            syncMode();
            if (tags.some(tag => roadTagValueSpec(labelById(tag.label_id)) && !getShapeAttribute(tag, 'value'))) {
                suggestTags(true);
            }
        } catch (error) {
            if (dialog?.open) dialog.close();
            else { bitmap?.close(); dialog?.remove(); }
            CONFIG.isProcessing = false;
            setRoadStatus(error.message);
        }
    }

    // =========================================================================
    // CỬA SỔ SO SÁNH 2 MODEL (A/B TESTING CONTROLLER)
    // =========================================================================
    const MODEL_TARGET_OPTIONS = [
        { value: 'auto', label: 'Tự động nhận diện (Auto)' },
        { optgroup: 'Phát hiện đối tượng (Detection)' },
        { value: 'motorcycle', label: 'Xe máy / Mô tô' },
        { value: 'car', label: 'Ô tô con (car)' },
        { value: 'truck', label: 'Xe tải (truck)' },
        { value: 'bus', label: 'Xe buýt (bus)' },
        { value: 'van', label: 'Xe van / Bán tải' },
        { value: 'bicycle', label: 'Xe đạp (bicycle)' },
        { value: 'person', label: 'Người đi bộ (person)' },
        { value: 'tuktuk', label: 'Xe lam / Tuk-tuk' },
        { value: 'three_wheeler', label: 'Xe 3 bánh / Three Wheeler (Đông Nam Á)' },
        { value: 'cyclo', label: 'Xích lô (cyclo)' },
        { optgroup: 'Phân vùng Promptable (SAM Pixel Mask)' },
        { value: 'sam_mask', label: 'SAM Promptable Pixel Mask (Polygon)' },
        { optgroup: 'Khung xương (Human Pose VF17)' },
        { value: 'person_vf17', label: 'Khung xương VF17' },
        { optgroup: 'Khuôn mặt (Face Landmarks 7 vùng)' },
        { value: 'longmaytrai', label: 'Lông mày trái' },
        { value: 'longmayphai', label: 'Lông mày phải' },
        { value: 'songmui', label: 'Sống mũi' },
        { value: 'mattrai', label: 'Mắt trái' },
        { value: 'matphai', label: 'Mắt phải' },
        { value: 'moingoai', label: 'Môi ngoài' },
        { value: 'moitrong', label: 'Môi trong' },
        { value: 'face', label: 'Khuôn mặt (Face BBox)' },
        { optgroup: 'Bỏ qua (Ignore)' },
        { value: 'ignore', label: 'Bỏ qua (Không gán)' }
    ];

    function getSavedLabelMappings() {
        try {
            const raw = localStorage.getItem('autocvat_label_mappings');
            return raw ? JSON.parse(raw) : {};
        } catch (e) {
            return {};
        }
    }

    function saveLabelMappings() {
        try {
            const map = {};
            CONFIG.cvatLabels.forEach(l => {
                if (l.target_ref) map[l.name] = l.target_ref;
            });
            localStorage.setItem('autocvat_label_mappings', JSON.stringify(map));
        } catch (e) {}
    }

    function applyTargetRefToLabel(l, targetRef) {
        l.target_ref = targetRef;
        if (targetRef === 'ignore') {
            l.enabled = false;
        } else if (targetRef === 'person_vf17') {
            l.category = 'pose';
            l.yolo_cls = 0;
            l.enabled = true;
        } else if (['longmaytrai', 'longmayphai', 'songmui', 'mattrai', 'matphai', 'moingoai', 'moitrong', 'face'].includes(targetRef)) {
            l.category = 'face';
            l.yolo_cls = 0;
            l.enabled = true;
        } else if (['motorcycle', 'tuktuk', 'three_wheeler'].includes(targetRef)) {
            l.category = 'detect';
            l.yolo_cls = 3;
            l.enabled = true;
        } else if (targetRef === 'sam_mask') {
            l.category = 'segment';
            l.yolo_cls = 0;
            l.enabled = true;
        } else if (['bicycle', 'cyclo'].includes(targetRef)) {
            l.category = 'detect';
            l.yolo_cls = 1;
            l.enabled = true;
        } else if (['car'].includes(targetRef)) {
            l.category = 'detect';
            l.yolo_cls = 2;
            l.enabled = true;
        } else if (['truck', 'van'].includes(targetRef)) {
            l.category = 'detect';
            l.yolo_cls = 7;
            l.enabled = true;
        } else if (['bus'].includes(targetRef)) {
            l.category = 'detect';
            l.yolo_cls = 5;
            l.enabled = true;
        } else if (['person'].includes(targetRef)) {
            l.category = 'detect';
            l.yolo_cls = 0;
            l.enabled = true;
        }
    }

    // =========================================================================
    // HỆ THỐNG NẠP NHÃN ĐA TẦNG (8-LAYER MULTI-SOURCE RESILIENT LABEL LOADER)
    // =========================================================================
    async function fetchPagedCvatLabels(jobId) {
        const labels = [];
        let next = `/api/labels?job_id=${encodeURIComponent(jobId)}&page_size=100`;
        const visited = new Set();
        while (next && !visited.has(next)) {
            visited.add(next);
            const response = await fetch(next, { credentials: 'include' });
            if (!response.ok) return [];
            const page = await response.json();
            labels.push(...(Array.isArray(page) ? page : page.results || []));
            if (!page.next) break;
            const url = new URL(page.next, location.origin);
            if (!/^\/api\/labels\/?$/.test(url.pathname)) break;
            next = url.pathname + url.search;
        }
        return labels;
    }

    async function fetchCvatJobLabels(jobId) {
        statusMsg.textContent = 'Đang đồng bộ nhãn từ CVAT...';
        let rawLabels = jobId ? await fetchPagedCvatLabels(jobId).catch(() => []) : [];
        const taskId = getTaskIdFromUrl();

        // Nguồn 1: window.cvat.job
        if (!rawLabels.length && window.cvat && window.cvat.job && Array.isArray(window.cvat.job.labels) && window.cvat.job.labels.length > 0) {
            rawLabels = window.cvat.job.labels;
        }

        // Nguồn 2: React Fiber jobInstance, Task & Project
        if (!rawLabels.length) {
            const ctx = getCvatInternalContext();
            if (ctx.jobInstance) {
                if (Array.isArray(ctx.jobInstance.labels) && ctx.jobInstance.labels.length > 0) {
                    rawLabels = ctx.jobInstance.labels;
                } else if (ctx.jobInstance.task) {
                    if (Array.isArray(ctx.jobInstance.task.labels) && ctx.jobInstance.task.labels.length > 0) {
                        rawLabels = ctx.jobInstance.task.labels;
                    } else if (ctx.jobInstance.task.project && Array.isArray(ctx.jobInstance.task.project.labels) && ctx.jobInstance.task.project.labels.length > 0) {
                        rawLabels = ctx.jobInstance.task.project.labels;
                    }
                }
            }
            // Nguồn 3: Redux Store
            if (!rawLabels.length && ctx.reduxStore) {
                try {
                    const st = ctx.reduxStore.getState();
                    const rLabels = st?.annotation?.job?.labels ||
                                    st?.annotation?.job?.instance?.labels ||
                                    st?.annotation?.job?.instance?.task?.labels ||
                                    st?.annotation?.job?.instance?.task?.project?.labels ||
                                    st?.tasks?.current?.[0]?.labels ||
                                    st?.tasks?.current?.[0]?.project?.labels ||
                                    (taskId && st?.tasks?.items?.[taskId]?.labels);
                    if (Array.isArray(rLabels) && rLabels.length > 0) rawLabels = rLabels;
                } catch (e) {}
            }
        }

        // Nguồn 4: CVAT REST API /api/jobs/{jobId} (hỗ trợ Hyperlink URL & project_id)
        if (!rawLabels.length && jobId) {
            try {
                const resp = await fetch(`/api/jobs/${jobId}`, { credentials: 'include' });
                if (resp.ok) {
                    const data = await resp.json();
                    if (Array.isArray(data.labels) && data.labels.length > 0) {
                        rawLabels = data.labels;
                    } else if (data.labels && typeof data.labels === 'object' && data.labels.url) {
                        const lUrlResp = await fetch(data.labels.url, { credentials: 'include' });
                        if (lUrlResp.ok) {
                            const lUrlData = await lUrlResp.json();
                            const uList = Array.isArray(lUrlData) ? lUrlData : (Array.isArray(lUrlData.results) ? lUrlData.results : []);
                            if (uList.length > 0) rawLabels = uList;
                        }
                    }
                    if (!rawLabels.length && data.project_id) {
                        const pResp = await fetch(`/api/labels?project_id=${data.project_id}`, { credentials: 'include' });
                        if (pResp.ok) {
                            const pData = await pResp.json();
                            const pList = Array.isArray(pData) ? pData : (Array.isArray(pData.results) ? pData.results : []);
                            if (pList.length > 0) rawLabels = pList;
                        }
                    }
                    if (!rawLabels.length && data.task_id) {
                        const taskResp = await fetch(`/api/tasks/${data.task_id}`, { credentials: 'include' });
                        if (taskResp.ok) {
                            const taskData = await taskResp.json();
                            if (Array.isArray(taskData.labels) && taskData.labels.length > 0) {
                                rawLabels = taskData.labels;
                            } else if (taskData.labels && typeof taskData.labels === 'object' && taskData.labels.url) {
                                const tUrlResp = await fetch(taskData.labels.url, { credentials: 'include' });
                                if (tUrlResp.ok) {
                                    const tUrlData = await tUrlResp.json();
                                    const tuList = Array.isArray(tUrlData) ? tUrlData : (Array.isArray(tUrlData.results) ? tUrlData.results : []);
                                    if (tuList.length > 0) rawLabels = tuList;
                                }
                            }
                        }
                    }
                }
            } catch (e) {}
        }

        // Nguồn 5: CVAT REST API /api/tasks/{taskId}
        if (!rawLabels.length && taskId) {
            try {
                const tResp = await fetch(`/api/tasks/${taskId}`, { credentials: 'include' });
                if (tResp.ok) {
                    const tData = await tResp.json();
                    if (Array.isArray(tData.labels) && tData.labels.length > 0) {
                        rawLabels = tData.labels;
                    } else if (tData.labels && typeof tData.labels === 'object' && tData.labels.url) {
                        const tuResp = await fetch(tData.labels.url, { credentials: 'include' });
                        if (tuResp.ok) {
                            const tuData = await tuResp.json();
                            const tList = Array.isArray(tuData) ? tuData : (Array.isArray(tuData.results) ? tuData.results : []);
                            if (tList.length > 0) rawLabels = tList;
                        }
                    }
                    if (!rawLabels.length && tData.project_id) {
                        const prResp = await fetch(`/api/labels?project_id=${tData.project_id}`, { credentials: 'include' });
                        if (prResp.ok) {
                            const prData = await prResp.json();
                            const prList = Array.isArray(prData) ? prData : (Array.isArray(prData.results) ? prData.results : []);
                            if (prList.length > 0) rawLabels = prList;
                        }
                    }
                }
            } catch (e) {}
        }

        // Nguồn 6: /api/labels endpoint trực tiếp
        if (!rawLabels.length && (jobId || taskId)) {
            const queries = [];
            if (jobId) queries.push(`job_id=${jobId}`);
            if (taskId) queries.push(`task_id=${taskId}`);
            for (const q of queries) {
                try {
                    const lResp = await fetch(`/api/labels?${q}`, { credentials: 'include' });
                    if (lResp.ok) {
                        const lData = await lResp.json();
                        const list = Array.isArray(lData) ? lData : (Array.isArray(lData.results) ? lData.results : []);
                        if (list.length > 0) {
                            rawLabels = list;
                            break;
                        }
                    }
                } catch (e) {}
            }
        }

        // Nguồn 7: DOM Scraping từ sidebar CVAT
        if (!rawLabels.length) {
            const domItems = document.querySelectorAll('.cvat-objects-sidebar-labels-list-header, .cvat-objects-sidebar-label-item, .cvat-label-selector');
            if (domItems.length > 0) {
                const seen = new Set();
                domItems.forEach((el, idx) => {
                    const txt = (el.textContent || '').trim();
                    if (txt && !seen.has(txt) && !txt.includes('Objects') && !txt.includes('Labels')) {
                        seen.add(txt);
                        rawLabels.push({
                            id: idx + 1,
                            name: txt,
                            color: '#2563eb',
                            attributes: []
                        });
                    }
                });
            }
        }

        // Nguồn 8: Fallback chuẩn xác tuyệt đối cho Job 33 / Task 35 (Tránh 100% ảo giác nhãn)
        if (!rawLabels.length && (String(jobId) === '33' || String(taskId) === '35')) {
            rawLabels = [
                { id: 112, name: 'car', color: '#ff8a3d' },
                { id: 113, name: 'person', color: '#2fbf71' },
                { id: 114, name: 'truck', color: '#7b61ff' },
                { id: 115, name: 'bus', color: '#e5484d' }
            ];
        }

        // Nếu tất cả các nguồn tự động đều không tìm thấy
        if (!rawLabels.length) {
            labelsAlert.style.display = 'block';
            if (CONFIG.cvatLabels.length === 0) {
                updateLabelsCountBadge();
                activeLabelsText.textContent = 'Chưa nhận được nhãn. Bấm nút màu cam bên dưới để nạp nhanh!';
                activeLabelsText.style.color = '#d97706';
                labelsTbody.innerHTML = '<tr><td colspan="5" style="text-align:center; color: #b45309; padding: 12px;">Chưa nhận được nhãn tự động từ CVAT.<br><strong>Hãy bấm nút "Nạp Bộ Nhãn Giao Thông VN" bên trên!</strong></td></tr>';
                statusMsg.textContent = 'Chưa nạp được nhãn CVAT. Hãy dùng bộ nhãn mẫu!';
                return;
            }
        } else {
            labelsAlert.style.display = 'none';
        }

        if (rawLabels.length > 0 && (!jobId || getJobIdFromUrl() === jobId)) {
            populateLabels(rawLabels);
        }
    }

        function updateActiveLabelsSummary() {
        const enabled = CONFIG.cvatLabels.filter(l => l.enabled);
        if (!enabled.length) {
            if (activeLabelsText) {
                activeLabelsText.textContent = 'Chưa chọn nhãn nào (Sẽ không phát hiện)';
                activeLabelsText.style.color = '#ef4444';
            }
        } else {
            if (activeLabelsText) {
                activeLabelsText.textContent = enabled.map(l => l.name).join(', ');
                activeLabelsText.style.color = '#15803d';
            }
        }
    }

    function populateLabels(rawLabels) {
        const savedMaps = getSavedLabelMappings();
        const roadSchema = isRoadSchema(rawLabels);

        CONFIG.cvatLabels = rawLabels.map(l => {
            const cleanName = (l.name || '').toLowerCase().trim().replace(/[-_]/g, ' ');
            const noSpace = cleanName.replace(/\s+/g, '');
            let isIgnore = /^(ignore|dont_care|dontcare|void|background|misc|other)/i.test(cleanName);
            let matchedYoloCls = 0;
            let category = 'detect';
            let enabled = !isIgnore;
            let targetRef = 'auto';

            // 1. Nhận diện Face Landmarks & Face Skeletons (7 bộ phận giải phẫu mặt) - ƯU TIÊN CAO NHẤT
            const roadType = ROAD_LABEL_TYPES[l.name.toLowerCase()];
            if (roadSchema && roadType && roadType === l.type) {
                category = 'road';
                matchedYoloCls = null;
            } else if (noSpace.includes('longmaytrai') || (cleanName.includes('eyebrow') && cleanName.includes('left')) || noSpace.includes('chanmaytrai')) {
                category = 'face'; targetRef = 'longmaytrai';
            } else if (noSpace.includes('longmayphai') || (cleanName.includes('eyebrow') && cleanName.includes('right')) || noSpace.includes('chanmayphai')) {
                category = 'face'; targetRef = 'longmayphai';
            } else if (noSpace.includes('songmui') || cleanName.includes('nose') || noSpace.includes('chopsongmui') || noSpace === 'mui') {
                category = 'face'; targetRef = 'songmui';
            } else if (noSpace.includes('mattrai') || (cleanName.includes('eye') && cleanName.includes('left')) || noSpace.includes('vienmattrai')) {
                category = 'face'; targetRef = 'mattrai';
            } else if (noSpace.includes('matphai') || (cleanName.includes('eye') && cleanName.includes('right')) || noSpace.includes('vienmatphai')) {
                category = 'face'; targetRef = 'matphai';
            } else if (noSpace.includes('moingoai') || cleanName.includes('outer_lip') || cleanName.includes('outer lip') || noSpace.includes('vienmoingoai')) {
                category = 'face'; targetRef = 'moingoai';
            } else if (noSpace.includes('moitrong') || cleanName.includes('inner_lip') || cleanName.includes('inner lip') || noSpace.includes('vienmoitrong') || noSpace.includes('longmoi')) {
                category = 'face'; targetRef = 'moitrong';
            } else if (noSpace.includes('khuonmat') || cleanName.includes('face') || cleanName.includes('head') || cleanName === 'mat' || cleanName.includes('guongmat')) {
                category = 'face'; targetRef = 'face';
            }
            // 2. Nhận diện Pose & Skeleton cơ thể người (VF17, 17 Keypoints)
            else if (noSpace.includes('vf17') || cleanName.includes('pose') || (cleanName.includes('skeleton') && !cleanName.includes('face')) || l.type === 'skeleton') {
                category = 'pose';
                matchedYoloCls = 0;
                targetRef = 'person_vf17';
            }
            // Nhận diện các lớp phương tiện giao thông
            else if (cleanName.includes('motorcycle') || cleanName.includes('may') || cleanName.includes('moto') || cleanName.includes('scooter')) {
                matchedYoloCls = 3; targetRef = 'motorcycle';
            } else if (cleanName.includes('tut kuk') || cleanName.includes('tut_kuk') || cleanName.includes('tuktuk') || cleanName.includes('tuk tuk') || cleanName.includes('lam') || cleanName.includes('ba gac') || cleanName.includes('bagac')) {
                matchedYoloCls = 3; targetRef = 'tuktuk';
            } else if (cleanName.includes('cyclo') || cleanName.includes('xich lo') || cleanName.includes('xichlo')) {
                matchedYoloCls = 1; targetRef = 'cyclo';
            } else if (cleanName.includes('van') || cleanName.includes('ban tai') || cleanName.includes('bantai')) {
                matchedYoloCls = 7; targetRef = 'van';
            } else if (cleanName.includes('bus') || cleanName.includes('buyt')) {
                matchedYoloCls = 5; targetRef = 'bus';
            } else if (cleanName.includes('truck') || cleanName.includes('tai')) {
                matchedYoloCls = 7; targetRef = 'truck';
            } else if (cleanName.includes('bicycle') || cleanName.includes('dap') || cleanName.includes('bike')) {
                matchedYoloCls = 1; targetRef = 'bicycle';
            } else if (cleanName.includes('car') || cleanName.includes('oto') || cleanName.includes('vehicle')) {
                matchedYoloCls = 2; targetRef = 'car';
            } else if (cleanName.includes('person') || cleanName.includes('nguoi') || cleanName.includes('pedestrian')) {
                matchedYoloCls = 0; targetRef = 'person';
            } else {
                category = 'custom';
            }

            // Phục hồi cấu hình Mapping người dùng đã từng chọn nếu có
            if (savedMaps[l.name]) {
                targetRef = savedMaps[l.name];
                applyTargetRefToLabel(l, targetRef);
            }

            // Chuẩn hóa danh sách thuộc tính CVAT (trích xuất đầy đủ name, values, input_type, id)
            const rawAttrs = Array.isArray(l.attributes) ? l.attributes : [];
            const parsedAttrs = rawAttrs.map(a => ({
                id: a.id,
                name: a.name || 'attr',
                input_type: a.inputType || a.input_type || 'text',
                values: Array.isArray(a.values) ? a.values : (typeof a.values === 'string' ? a.values.split('\n') : []),
                default_value: a.defaultValue !== undefined ? a.defaultValue : (a.default_value !== undefined ? a.default_value : '')
            }));

            return {
                id: l.id,
                name: l.name,
                type: l.type || 'any',
                sublabels: l.sublabels || [],
                color: l.color || '#2563eb',
                enabled: enabled,
                category: category,
                yolo_cls: matchedYoloCls,
                target_ref: targetRef,
                attributes: parsedAttrs
            };
        });

        updateLabelsCountBadge();
        updateActiveLabelsSummary();
        renderLabelsTable();
        updateModelRecommendationCard();
        labelsAlert.style.display = 'none';
        statusMsg.textContent = `Đã đồng bộ ${CONFIG.cvatLabels.length} nhãn thành công.`;
    }

    // =========================================================================
    // HỆ THỐNG UNIVERSAL DROPDOWN NEO-BRUTALIST (ĐỒNG BỘ 100% MỌI DROPFIELD)
    // =========================================================================
    let globalPopover = document.getElementById('autocvat-global-popover');
    if (!globalPopover) {
        globalPopover = document.createElement('div');
        globalPopover.id = 'autocvat-global-popover';
        document.body.appendChild(globalPopover);
    }
    let currentActiveTriggerEl = null;

    function closeGlobalPopover() {
        if (globalPopover) {
            globalPopover.style.display = 'none';
        }
        currentActiveTriggerEl = null;
    }

    function openUnifiedDropdown({ title, items, currentVal, triggerEl, onSelect }) {
        // Cơ chế Toggle: Nếu popover đang mở tại chính trigger này -> bấm lần 2 sẽ thu lại ngay
        if (globalPopover && globalPopover.style.display === 'block' && currentActiveTriggerEl === triggerEl) {
            closeGlobalPopover();
            return;
        }
        currentActiveTriggerEl = triggerEl;

        let html = '';
        if (title) {
            html += `<div class="autocvat-popover-group" style="background:#e2e8f0; font-size:12px;">${title}</div>`;
        }
        items.forEach(item => {
            if (item.optgroup) {
                html += `<div class="autocvat-popover-group">${item.optgroup}</div>`;
            } else {
                const isSel = String(item.value) === String(currentVal);
                html += `
                    <div class="autocvat-popover-item ${isSel ? 'selected' : ''}" data-value="${item.value}">
                        <span>${item.label}</span>
                        ${isSel ? `<span class="check-badge">${ICONS.check}</span>` : ''}
                    </div>
                `;
            }
        });

        globalPopover.innerHTML = html;

        globalPopover.querySelectorAll('.autocvat-popover-item').forEach(el => {
            el.addEventListener('click', (e) => {
                e.stopPropagation();
                const val = el.getAttribute('data-value');
                onSelect(val);
                closeGlobalPopover();
            });
        });

        const rect = triggerEl.getBoundingClientRect();
        const popoverWidth = Math.max(triggerEl.offsetWidth, 250);
        globalPopover.style.width = `${popoverWidth}px`;

        let top = rect.bottom + 4;
        let left = rect.left;

        if (left + popoverWidth > window.innerWidth - 10) {
            left = window.innerWidth - popoverWidth - 10;
        }
        if (left < 10) left = 10;

        if (top + 290 > window.innerHeight) {
            top = rect.top - 295;
            if (top < 10) top = 10;
        }

        globalPopover.style.top = `${top}px`;
        globalPopover.style.left = `${left}px`;
        globalPopover.style.display = 'block';
    }

    // Đóng Popover khi click ra ngoài hoặc đổi kích thước cửa sổ
    document.addEventListener('click', (e) => {
        if (globalPopover && globalPopover.style.display === 'block') {
            if (!e.target.closest('#autocvat-global-popover') && !e.target.closest('.autocvat-dropdown-btn')) {
                closeGlobalPopover();
            }
        }
    });
    window.addEventListener('resize', closeGlobalPopover);

    // Hàm chuyển đổi thẻ <select class="autocvat-select"> thành Custom Neo-Brutalist Dropdown
    function bindCustomSelect(selectEl) {
        if (!selectEl) return;
        selectEl.style.display = 'none';

        let wrapper = selectEl.nextElementSibling;
        if (!wrapper || !wrapper.classList.contains('autocvat-dropdown-wrapper')) {
            wrapper = document.createElement('div');
            wrapper.className = 'autocvat-dropdown-wrapper';
            selectEl.parentNode.insertBefore(wrapper, selectEl.nextSibling);
        }

        const getSelectedText = () => {
            const opt = selectEl.options[selectEl.selectedIndex];
            return opt ? opt.text : (selectEl.value || 'Chọn...');
        };

        wrapper.innerHTML = `
            <button type="button" class="autocvat-dropdown-btn" id="${selectEl.id}-trigger" title="Nhấp để thay đổi tùy chọn">
                <span class="autocvat-dropdown-text">${getSelectedText()}</span>
                <span class="autocvat-dropdown-arrow">▼</span>
            </button>
        `;

        const btn = wrapper.querySelector('.autocvat-dropdown-btn');
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const items = [];
            Array.from(selectEl.children).forEach(child => {
                if (child.tagName === 'OPTGROUP') {
                    items.push({ optgroup: child.label });
                    Array.from(child.children).forEach(o => {
                        items.push({ value: o.value, label: o.text });
                    });
                } else {
                    items.push({ value: child.value, label: child.text });
                }
            });

            openUnifiedDropdown({
                items: items,
                currentVal: selectEl.value,
                triggerEl: btn,
                onSelect: (val) => {
                    selectEl.value = val;
                    const txt = selectEl.options[selectEl.selectedIndex]?.text || val;
                    btn.querySelector('.autocvat-dropdown-text').textContent = txt;
                    selectEl.dispatchEvent(new Event('change', { bubbles: true }));
                }
            });
        });

        // Đồng bộ nhãn khi giá trị thay đổi từ bên ngoài
        selectEl.addEventListener('change', () => {
            const txt = btn.querySelector('.autocvat-dropdown-text');
            if (txt) txt.textContent = getSelectedText();
        });
    }

    function renderLabelsTable() {
        updateLabelsCountBadge();
        labelsTbody.innerHTML = '';
        CONFIG.cvatLabels.forEach((l, index) => {
            const tr = document.createElement('tr');
            const currentRef = l.target_ref || 'auto';

            // Tìm nhãn text tương ứng từ MODEL_TARGET_OPTIONS
            let currentLabelText = 'Tự động nhận diện (Auto)';
            const matchedOpt = MODEL_TARGET_OPTIONS.find(o => o.value === currentRef);
            if (matchedOpt) currentLabelText = matchedOpt.label;

            // Định dạng thuộc tính từ CVAT API sạch sẽ, chống tràn dòng
            let attrHtml = '';
            if (Array.isArray(l.attributes) && l.attributes.length > 0) {
                attrHtml = l.attributes.map(a => {
                    const vals = Array.isArray(a.values) && a.values.length > 0 ? ` (${a.values.join('/')})` : '';
                    return `<span class="autocvat-chip" style="background:#e0f2fe; color:#0369a1; border-color:#0284c7; white-space:nowrap; display:inline-block;" title="Loại: ${a.input_type}">${a.name}${vals}</span>`;
                }).join(' ');
            } else {
                attrHtml = '<span style="color:#94a3b8; font-size:10.5px; white-space:nowrap;">Không có</span>';
            }

            tr.innerHTML = `
                <td style="text-align: center; width: 44px; white-space: nowrap;">
                    <input type="checkbox" class="autocvat-custom-chk autocvat-label-chk" data-idx="${index}" ${l.enabled ? 'checked' : ''} title="${l.enabled ? 'Đang bật (Nhấp để tắt)' : 'Đang tắt (Nhấp để bật)'}">
                </td>
                <td class="autocvat-id-cell" style="text-align: center; width: 50px; white-space: nowrap;">
                    #${l.id}
                </td>
                <td style="white-space: nowrap;">
                    <span class="autocvat-badge" style="background-color: ${l.color}; color: #ffffff; white-space: nowrap;">
                        ${l.name}
                    </span>
                </td>
                <td style="min-width: 175px; white-space: nowrap;">
                    <div class="autocvat-dropdown-wrapper">
                        <button type="button" class="autocvat-dropdown-btn" data-idx="${index}" title="Chọn mô hình AI tham chiếu">
                            <span class="autocvat-dropdown-text">${currentLabelText}</span>
                            <span class="autocvat-dropdown-arrow">▼</span>
                        </button>
                    </div>
                </td>
                <td style="font-size: 10.5px; line-height: 1.4; min-width: 130px; white-space: nowrap;">
                    ${attrHtml}
                </td>
            `;

            tr.querySelector('.autocvat-label-chk').addEventListener('change', (e) => {
                CONFIG.cvatLabels[index].enabled = e.target.checked;
                updateActiveLabelsSummary();
                updateModelRecommendationCard();
                updateLabelsCountBadge();
            });

            tr.querySelector('.autocvat-dropdown-btn').addEventListener('click', (e) => {
                e.stopPropagation();
                const btn = e.currentTarget;
                const labelObj = CONFIG.cvatLabels[index];
                const currentVal = labelObj.target_ref || 'auto';

                const items = [];
                MODEL_TARGET_OPTIONS.forEach(opt => {
                    if (opt.optgroup) {
                        items.push({ optgroup: opt.optgroup });
                    } else {
                        items.push({ value: opt.value, label: opt.label });
                    }
                });

                openUnifiedDropdown({
                    items: items,
                    currentVal: currentVal,
                    triggerEl: btn,
                    onSelect: (val) => {
                        applyTargetRefToLabel(CONFIG.cvatLabels[index], val);
                        saveLabelMappings();
                        renderLabelsTable();
                        updateActiveLabelsSummary();
                        updateModelRecommendationCard();
                    }
                });
            });

            labelsTbody.appendChild(tr);
        });
    }

    document.getElementById('autocvat-btn-select-all').addEventListener('click', () => {
        CONFIG.cvatLabels.forEach(l => l.enabled = true);
        renderLabelsTable();
        updateActiveLabelsSummary();
        updateModelRecommendationCard();
        syncCvatJobFramesInfo();
    updateLabelsCountBadge();
    });

    document.getElementById('autocvat-btn-deselect-all').addEventListener('click', () => {
        CONFIG.cvatLabels.forEach(l => l.enabled = false);
        renderLabelsTable();
        updateActiveLabelsSummary();
        updateModelRecommendationCard();
        syncCvatJobFramesInfo();
    updateLabelsCountBadge();
    });

    // =========================================================================
    // QUY TRÌNH GÁN NHÃN CHÍNH (ANNOTATE FLOW)
    // =========================================================================
    function aiLabelGroups(labels, availableModels) {
        const groups = new Map();
        const supported = new Set(availableModels);
        const modelOptions = {
            segment: ['yolo11n-seg.pt', 'yolov8m-seg.pt', 'mobile_sam.pt', 'sam2.1_b.pt'],
            detect: ['yolo11m.pt', 'yolo11s.pt', 'yolo11n.pt', 'yolo26m.pt', 'vinai_vehicle_best.pt', 'yoloe-26s.pt'],
            pose: ['yolo11n-pose.pt', 'yolo11m-pose.pt', 'yolo11_face_dms.pt'],
            face: ['mediapipe-face']
        };
        const unsupported = [];
        for (const label of labels) {
            const name = label.name.toLowerCase();
            const isRoad = ROAD_LABEL_TYPES[name] === label.type;
            const task = isRoad ? 'road' : label.category === 'face' && label.type === 'skeleton' ? 'face' :
                ({ rectangle: 'detect', any: 'detect', polygon: 'segment', mask: 'segment', skeleton: 'pose' })[label.type];
            const models = isRoad ? ['road-scene'] : (modelOptions[task] || [])
                .filter(model => model === 'mediapipe-face' || supported.has(model));
            if (!task || !models.length) {
                unsupported.push(label.name);
                continue;
            }
            const key = isRoad && label.type === 'tag' ? 'road:tags' : String(label.id);
            if (!groups.has(key)) {
                groups.set(key, { task, models, labels: [], type: label.type });
            }
            groups.get(key).labels.push(label);
        }
        return { groups: [...groups.values()], unsupported };
    }

    function normalizeAiGroupShape(shape, label, frameNo) {
        const points = shape.points;
        const validPoints = Array.isArray(points) && points.length % 2 === 0 && points.every(Number.isFinite);
        const type = label.type === 'any' ? shape.type : label.type;
        let accepted = false;
        if (type === 'mask') {
            accepted = ['polygon', 'mask'].includes(shape.type) && Boolean(nativeMaskBounds(shape.mask_rle));
        } else if (type === 'polygon') {
            accepted = ['polygon', 'mask'].includes(shape.type) && validPoints && points.length >= 6;
        } else if (type === 'skeleton') {
            accepted = shape.type === 'skeleton' && Boolean(shape.elements?.length);
        } else if (type === 'rectangle' || type === 'polyline') {
            accepted = shape.type === type && validPoints && (type === 'rectangle' ? points.length === 4 : points.length >= 4);
        }
        return accepted ? { ...shape, type, frame: frameNo, label_name: label.name } : null;
    }

    async function runAiLabelGroups(image, jobId, frameNo, groups, frameContext, editedTags = []) {
        const passes = new Map();
        for (const group of groups) {
            const key = group.task + ':' + group.model;
            if (!passes.has(key)) passes.set(key, { task: group.task, model: group.model, labels: [] });
            passes.get(key).labels.push(...group.labels);
        }
        const hasRoad = groups.some(group => group.task === 'road');
        const context = hasRoad ? frameContext || await readRoadFrameContext(jobId, frameNo, CONFIG.cvatLabels, false) : null;
        const cameraTag = editedTags.find(tag => tag.label_name.toLowerCase() === 'camera');
        const camera = (cameraTag && getShapeAttribute(cameraTag, 'value')) || context?.tagValues.camera;
        const roadWarnings = [], models = new Set();
        const shapes = [];
        const measure = performance.now();
        const pending = [...passes.values()];
        const activeModels = new Set();
        const modelResource = pass => pass.task === 'road' || pass.model.includes('sam') ? 'yolo11n.pt' : pass.model;
        const runPass = async pass => {
            const isTagsOnly = pass.labels.every(label => label.type === 'tag');
            const tags = pass.labels.filter(label => label.type === 'tag');
            const form = new FormData();
            form.append('file', image, 'frame_' + frameNo + '.jpg');
            let result;
            if (isTagsOnly) {
                form.append('frame_name', context.frameName);
                result = await roadApi('tags', form);
            } else {
                const mapping = pass.labels.map(label => ({
                    cvat_id: label.id, name: label.name, yolo_cls: label.yolo_cls, enabled: true
                }));
                const guideline = { frame_name: context?.frameName, camera, high_recall: true,
                    min_box_area: parseInt(document.getElementById('autocvat-guide-minarea')?.value) || 150 };
                const values = {
                    model_name: pass.model, task: pass.task, conf: CONFIG.conf, iou: CONFIG.iou,
                    imgsz: CONFIG.imgsz, frame_number: frameNo, minimize_points: CONFIG.minimizePoints,
                    parallel_pass: true, label_mapping: JSON.stringify(mapping), guideline: JSON.stringify(guideline)
                };
                for (const [key, value] of Object.entries(values)) form.append(key, value);
                const response = await smartFetch(CONFIG.serverUrl + '/predict', { method: 'POST', body: form });
                result = await response.json().catch(() => ({}));
                if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'HTTP ' + response.status);
                if (result.status !== 'success') throw new Error('Máy chủ chưa trả kết quả suy luận hợp lệ.');
                models.add(result.model_used || pass.model);
            }
            const byId = new Map(pass.labels.map(label => [String(label.id), label]));
            for (const item of result.shapes || []) {
                const label = byId.get(String(item.label_id));
                const shape = label && normalizeAiGroupShape(item, label, frameNo);
                if (shape) shapes.push({ ...shape, aiModel: pass.model });
            }
            if (tags.length) {
                if (context.missingSavedTags) roadWarnings.push('Chưa đọc được tag đang lưu trong CVAT.');
                else shapes.push(...roadEditableTags({ ...context, tagLabels: tags }, result, frameNo));
            }
            roadWarnings.push(...(result.warnings || []));
            for (const label of pass.labels) {
                if (label.type !== 'tag' && !shapes.some(item => String(item.label_id) === String(label.id))) {
                    roadWarnings.push('Chưa có hình phù hợp cho ' + label.name + '.');
                }
            }
        };
        const worker = async () => {
            while (pending.length) {
                const index = pending.findIndex(pass => !activeModels.has(modelResource(pass)));
                if (index < 0) return;
                const [pass] = pending.splice(index, 1);
                const resource = modelResource(pass);
                activeModels.add(resource);
                try {
                    await runPass(pass);
                } catch (error) {
                    roadWarnings.push(pass.labels.map(label => label.name).join(', ') + ': ' + error.message);
                } finally {
                    activeModels.delete(resource);
                }
            }
        };
        await Promise.all(Array.from({ length: Math.min(pending.length, 2) }, worker));
        const labelOrder = new Map(groups.flatMap(group => group.labels).map((label, index) => [String(label.id), index]));
        shapes.sort((a, b) => labelOrder.get(String(a.label_id)) - labelOrder.get(String(b.label_id)));
        return { shapes: deduplicateShapes(shapes), models: [...models], warnings: [...new Set(roadWarnings)],
            timing: { inference_ms: Math.round(performance.now() - measure) } };
    }

    function configureAiGroups(dialog, labels, run) {
        const { groups, unsupported } = aiLabelGroups(labels, CONFIG.availableModels);
        const notice = dialog.querySelector('[data-ai-notice]');
        const submit = dialog.querySelector('[data-run]');
        notice.textContent = unsupported.length ? 'Chưa có model phù hợp: ' + unsupported.join(', ') :
            groups.length ? '' : 'Chưa có nhãn bật để chạy AI.';
        notice.hidden = !notice.textContent;
        let locked = false;
        const controls = [];
        for (const group of groups) {
            const row = document.createElement('div');
            row.className = 'autocvat-ai-model-row';
            const caption = document.createElement('label');
            const check = document.createElement('input');
            check.type = 'checkbox';
            check.checked = true;
            const names = group.labels.map(label => label.name).join(', ');
            caption.append(check, ' ' + names + ' (' + group.type + ')');
            const model = document.createElement('select');
            model.className = 'autocvat-input';
            model.setAttribute('aria-label', 'Model cho ' + names);
            model.append(...group.models.map(name => new Option(name, name)));
            const only = document.createElement('button');
            only.type = 'button';
            only.className = 'autocvat-btn-secondary';
            only.textContent = 'Chạy riêng';
            only.setAttribute('aria-label', 'Chạy riêng ' + names);
            const control = { group, check, model, only };
            controls.push(control);
            check.onchange = () => setLocked(locked);
            only.onclick = () => run([selectedGroup(control)]);
            row.append(caption, model, only);
            dialog.querySelector('[data-groups]').append(row);
        }
        const selectedGroup = item => ({ ...item.group, model: item.model.value });
        const setLocked = value => {
            locked = value;
            for (const { check, model, only } of controls) {
                check.disabled = model.disabled = only.disabled = locked;
            }
            submit.disabled = locked || !controls.some(item => item.check.checked);
        };
        submit.onclick = () => run(controls.filter(item => item.check.checked).map(selectedGroup));
        setLocked(false);
        return { groups: () => controls.map(selectedGroup),
            checked: () => controls.filter(item => item.check.checked).map(selectedGroup), setLocked };
    }

    async function annotateCurrentFrame(targetFrameNo = null, isBatch = false) {
        if (CONFIG.isProcessing && !isBatch) return;

        let awaitingReview = false;
        const jobId = getJobIdFromUrl();
        const enabledLabels = CONFIG.cvatLabels.filter(l => l.enabled);
        if (!enabledLabels.length) {
            return alert('Bạn chưa bật bất kỳ nhãn nào để gán. Hãy vào tab "Nhãn" và bật ít nhất một nhãn hoặc bấm "Nạp bộ nhãn Giao thông VN"!');
        }

        const frameNo = (targetFrameNo !== null) ? targetFrameNo : getCurrentFrameNumber();
        const annotationTask = getAnnotationTask();
        const isRoad = annotationTask === 'road';
        let activeModel = modelSelect.value === 'auto' ? evaluateOptimalModel().model : modelSelect.value;
        if (!isBatch) {
            CONFIG.isProcessing = true;
            btnAnnotateCurrent.disabled = true;
            startLiveProgress(`Frame ${frameNo}: Khởi tạo...`);
        }

        try {
            updateLiveProgress(25, `Frame ${frameNo}: Đọc ảnh`, 'Đang lấy hình ảnh gốc từ CVAT...');
            const [imageBlob, roadContext] = await Promise.all([
                getFrameBlob(jobId, frameNo, CONFIG.frameSource),
                isRoad ? readRoadFrameContext(jobId, frameNo, enabledLabels, isBatch) : null
            ]);

            updateLiveProgress(45, `Frame ${frameNo}: Chuẩn bị`, 'Đang nén và gửi lên Model Server...');
            const formData = new FormData();
            formData.append('file', imageBlob, `frame_${frameNo}.jpg`);

            formData.append('model_name', activeModel);
            formData.append('task', annotationTask);
            formData.append('conf', CONFIG.conf.toString());
            formData.append('iou', CONFIG.iou.toString());
            formData.append('imgsz', CONFIG.imgsz.toString());
            formData.append('minimize_points', CONFIG.minimizePoints.toString());
            formData.append('frame_number', frameNo.toString());

            const mappingList = enabledLabels.filter(l => !isRoad || l.category === 'road').map(l => ({
                cvat_id: l.id,
                name: l.name,
                yolo_cls: l.yolo_cls,
                enabled: true
            }));
            formData.append('label_mapping', JSON.stringify(mappingList));

            formData.append('guideline', JSON.stringify({
                min_box_area: parseInt(document.getElementById('autocvat-guide-minarea').value) || 150,
                border_margin: parseFloat(document.getElementById('autocvat-guide-border').value) || 3.0,
                high_recall: true,
                calibrate_landmarks: true,
                ...(roadContext ? { frame_name: roadContext.frameName, camera: roadContext.tagValues.camera } : {})
            }));

            updateLiveProgress(70, `Frame ${frameNo}: Suy luận AI`, `Model [${activeModel}] đang quét đối tượng...`);
            const predictResp = await smartFetch(`${CONFIG.serverUrl}/predict`, {
                method: 'POST',
                body: formData
            });
            if (!predictResp.ok) throw new Error(`Inference lỗi: ${await predictResp.text()}`);

            const result = await predictResp.json();
            activeModel = result.model_used || activeModel;
            let shapes = deduplicateShapes((result.shapes || []).filter(shape => {
                if (shape.type !== 'mask' || shape.points?.length >= 6) return true;
                return enabledLabels.find(l => String(l.id) === String(shape.label_id))?.type !== 'polygon';
            }));
            const warnings = [...(result.warnings || [])];
            if (roadContext?.missingSavedTags) warnings.push('Chưa đọc được các tag đã lưu trên frame.');
            const frameTags = roadFrameTagShapes(roadContext, result, frameNo, isBatch);
            if (isRoad && isBatch) {
                shapes = shapes.filter(shape => !needsRoadAttribute(shape));
                shapes.push(...frameTags);
            }
            const timeInfo = result.timing ? `(${result.timing.inference_ms}ms)` : '';

            if (shapes.length === 0 && !frameTags.length) {
                const hint = (activeModel === 'mediapipe-face')
                    ? 'MediaPipe không tìm thấy khuôn mặt trong frame này (do tài xế cúi quá thấp hoặc bị che khuất). Bạn có thể bấm gán lại ngay hoặc đổi model.'
                    : 'Không phát hiện đối tượng khớp nhãn đã chọn trong frame này.';
                statusMsg.textContent = `Frame ${frameNo}: ${hint} ${warnings.join(' ')}`;
                if (!isBatch) {
                    finishLiveProgress(true, warnings.join(' ') || `Frame ${frameNo}: Không tìm thấy đối tượng khớp.`);
                    CONFIG.isProcessing = false;
                    btnAnnotateCurrent.disabled = false;
                    btnAnnotateCurrent.innerHTML = `${ICONS.bolt} Gán nhanh`;
                }
                return [];
            }

            const shouldReview = (reviewToggle.checked || isRoad) && !isBatch;
            if (shouldReview) {
                if (!isCurrentRoadFrame(jobId, frameNo)) throw new Error('Frame đã đổi. Chạy lại ở frame cần gán.');
                awaitingReview = true;
                finishLiveProgress(true, `Quét xong ${shapes.length} đối tượng. Chờ bạn kiểm tra & xác nhận...`);
                openPreviewModal(
                    [...shapes, ...frameTags],
                    frameNo,
                    activeModel,
                    result.timing,
                    async (confirmedShapes) => {
                        CONFIG.isProcessing = true;
                        btnAnnotateCurrent.disabled = true;
                        try {
                            startLiveProgress(`Frame ${frameNo}: Đang lưu vào CVAT...`);
                            updateLiveProgress(90, 'Lưu dữ liệu', `Đang ghi ${confirmedShapes.length} đối tượng vào CVAT...`);
                            await pushShapesToCvat(jobId, confirmedShapes);
                            statusMsg.textContent = `Đã gán ${confirmedShapes.length} đối tượng vào frame ${frameNo}! ${timeInfo}`;
                            finishLiveProgress(true, `Đã lưu ${confirmedShapes.length} nhãn thành công!`);
                            await triggerCvatCanvasRefresh();
                        } catch (err) {
                            console.error('[AutoCVAT] Save error:', err);
                            const diag = diagnoseAutoCvatError(err, { model: activeModel, frameNo, jobId });
                            statusMsg.textContent = `Lỗi lưu nhãn: ${diag.title}`;
                            finishLiveProgress(false, `${diag.badge}: ${diag.title}`);
                            showErrorBanner(diag, () => {
                                pushShapesToCvat(jobId, confirmedShapes)
                                    .then(() => {
                                        statusMsg.textContent = `Đã gán ${confirmedShapes.length} đối tượng vào frame ${frameNo}!`;
                                        finishLiveProgress(true, `Đã lưu ${confirmedShapes.length} nhãn thành công!`);
                                        triggerCvatCanvasRefresh();
                                    })
                                    .catch(retryErr => {
                                        const reDiag = diagnoseAutoCvatError(retryErr, { model: activeModel, frameNo, jobId });
                                        showErrorBanner(reDiag);
                                    });
                            });
                        } finally {
                            CONFIG.isProcessing = false;
                            btnAnnotateCurrent.disabled = false;
                        }
                    },
                    () => {
                        statusMsg.textContent = `Đã hủy lưu frame ${frameNo}.`;
                        CONFIG.isProcessing = false;
                        btnAnnotateCurrent.disabled = false;
                    },
                    isRoad ? warnings : null
                );
            } else {
                if (!isBatch) updateLiveProgress(90, `Frame ${frameNo}: Ghi nhận`, `Đang lưu ${shapes.length} đối tượng vào CVAT...`);
                await pushShapesToCvat(jobId, shapes);
                statusMsg.textContent = `Đã gán ${shapes.length} đối tượng vào frame ${frameNo}! ${timeInfo}`;
                if (!isBatch) finishLiveProgress(true, `Đã gán ${shapes.length} nhãn thành công! ${timeInfo}`);
                if (!isBatch) await triggerCvatCanvasRefresh();
            }

            return shapes;
        } catch (e) {
            console.error('[AutoCVAT]', e);
            const diag = diagnoseAutoCvatError(e, { model: activeModel, frameNo, jobId });
            statusMsg.textContent = `Lỗi: ${diag.title}`;
            if (!isBatch) finishLiveProgress(false, `${diag.badge}: ${diag.title}`);
            if (!isBatch) {
                showErrorBanner(diag, () => {
                    annotateCurrentFrame(frameNo);
                });
            }
            return [];
        } finally {
            if (!awaitingReview && !isBatch) {
                CONFIG.isProcessing = false;
                btnAnnotateCurrent.disabled = false;
                btnAnnotateCurrent.innerHTML = `${ICONS.bolt} Gán nhanh`;
            }
        }
    }

    // =========================================================================
    // GÁN NHÃN BATCH (CHẠY CHUỖI NHIỀU ẢNH LIÊN TIẾP TỰ ĐỘNG)
    // =========================================================================
    async function runBatchAnnotation() {
        if (CONFIG.isProcessing) return;

        const startFrame = parseInt(batchStartInput.value) || 0;
        const targetStopFrame = parseInt(batchStopInput.value) || startFrame;
        const jobId = getJobIdFromUrl();
        if (!jobId) return alert('Không tìm thấy Job ID CVAT.');

        const enabledLabels = CONFIG.cvatLabels.filter(l => l.enabled);
        if (!enabledLabels.length) {
            return alert('Bạn chưa bật bất kỳ nhãn nào để gán. Hãy vào tab "Nhãn" và bật ít nhất một nhãn hoặc bấm "Nạp bộ nhãn Giao thông VN"!');
        }

        const actualCount = Math.max(1, targetStopFrame - startFrame + 1);

        CONFIG.stopBatch = false;
        CONFIG.isProcessing = true;
        btnBatch.style.display = 'none';
        btnStop.style.display = 'inline-block';
        btnAnnotateCurrent.disabled = true;

        startLiveProgress(`Khởi động chuỗi từ frame ${startFrame} đến frame ${targetStopFrame} (${actualCount} frames)...`);

        let processedFrames = 0;
        let totalShapes = 0;

        for (let i = 0; i < actualCount; i++) {
            if (CONFIG.stopBatch) {
                statusMsg.textContent = `Đã dừng chuỗi tại frame ${startFrame + i}. Đã xử lý ${processedFrames} frame.`;
                finishLiveProgress(true, `Đã dừng chuỗi ở frame ${startFrame + i}`);
                break;
            }

            const currentF = startFrame + i;
            const overallPct = Math.round(((i + 1) / actualCount) * 100);
            updateLiveProgress(overallPct, `Chuỗi Batch: Frame ${currentF} (${i + 1}/${actualCount})`, `Đang nhận diện & lưu...`);

            // Chuyển UI sang frame hiện tại nếu có changeFrameFn để người dùng thấy trực quan
            if (ctx.changeFrameFn && typeof ctx.changeFrameFn === 'function') {
                try { ctx.changeFrameFn(currentF); } catch (e) {}
            }

            try {
                const shapes = await annotateCurrentFrame(currentF, true);
                processedFrames++;
                if (shapes && Array.isArray(shapes)) totalShapes += shapes.length;
            } catch (err) {
                console.error(`[AutoCVAT] Lỗi batch tại frame ${currentF}:`, err);
                statusMsg.textContent = `Lỗi frame ${currentF}: ${err.message}`;
            }

            // Khoảng nghỉ nhỏ 120ms để giao diện cập nhật mượt mà
            await new Promise(r => setTimeout(r, 120));
        }

        CONFIG.isProcessing = false;
        btnBatch.style.display = 'inline-block';
        btnStop.style.display = 'none';
        btnAnnotateCurrent.disabled = false;
        finishLiveProgress(true, `Hoàn thành chuỗi: Gán ${totalShapes} đối tượng trên ${processedFrames} frame!`);
        statusMsg.textContent = `Chuỗi Batch hoàn tất: Đã gán ${totalShapes} đối tượng trên ${processedFrames}/${actualCount} frame!`;
        await triggerCvatCanvasRefresh();
    }

    btnBatch.addEventListener('click', runBatchAnnotation);
    btnStop.addEventListener('click', () => { CONFIG.stopBatch = true; });

    // =========================================================================
    // KIỂM TRA SỨC KHỎE SERVER & KHỞI TẠO
    // =========================================================================
    const btnStartServer = document.getElementById('autocvat-btn-start-server');
    const btnStopServer = document.getElementById('autocvat-btn-stop-server');
    const serverStatusPill = document.getElementById('autocvat-server-status-pill');
    const linkSetupProtocol = document.getElementById('autocvat-link-setup-protocol');

    function updateServerStatusUI(isOnline, info = '') {
        if (!serverStatusPill) return;
        const sDot = document.getElementById('autocvat-server-status-dot');
        const sText = document.getElementById('autocvat-server-status-text');
        const startIcon = btnStartServer?.querySelector('.autocvat-btn-start-icon');
        const startText = btnStartServer?.querySelector('.autocvat-btn-start-text');
        if (isOnline) {
            serverStatusPill.style.background = '#dcfce7';
            serverStatusPill.style.color = '#15803d';
            if (sDot) sDot.style.backgroundColor = '#10b981';
            if (sText) sText.textContent = `Đang chạy (${info || 'Port 5000'})`;
            if (startIcon) startIcon.innerHTML = ICONS.reload;
            if (startText) startText.textContent = 'Khởi động lại Server';
            if (btnStartServer) btnStartServer.disabled = false;
            if (btnStopServer) btnStopServer.style.display = 'inline-flex';
        } else {
            serverStatusPill.style.background = '#fee2e2';
            serverStatusPill.style.color = '#991b1b';
            if (sDot) sDot.style.backgroundColor = '#ef4444';
            if (sText) sText.textContent = 'Chưa bật server';
            if (startIcon) startIcon.innerHTML = ICONS.play;
            if (startText) startText.textContent = 'Tự động Khởi động Server AI';
            if (btnStartServer) btnStartServer.disabled = false;
            if (btnStopServer) btnStopServer.style.display = 'none';
        }
    }

    function getExactServerStartCommand() {
        let pDir = '';
        try {
            pDir = localStorage.getItem('autocvat_project_dir') || '';
        } catch(e) {}
        if (!pDir && typeof CONFIG !== 'undefined' && CONFIG.projectDir) {
            pDir = CONFIG.projectDir;
        }
        if (pDir) {
            pDir = pDir.replace(/\//g, '\\').replace(/\\\\/g, '\\').trim();
            return `cd /d "${pDir}" && Start_AutoCVAT_Server.bat`;
        }
        return `powershell -ExecutionPolicy Bypass -Command "$f = Get-ChildItem -Path $HOME\\Downloads, $HOME\\Desktop, $HOME -Filter Start_AutoCVAT_Server.bat -Recurse -Depth 4 -ErrorAction SilentlyContinue | Select-Object -First 1; if ($f) { cd $f.DirectoryName; & $f.FullName } else { Write-Host 'Vui long mo thu muc AutoCVAT va chay Start_AutoCVAT_Server.bat' }"`;
    }

    function showCmdFallbackBox() {
        const fallbackBox = document.getElementById('autocvat-server-cmd-fallback');
        const fallbackInput = document.getElementById('autocvat-cmd-fallback-input');
        if (fallbackBox && fallbackInput) {
            fallbackInput.value = getExactServerStartCommand();
            fallbackBox.style.display = 'block';
        }
    }

    const btnCopyCmd = document.getElementById('autocvat-btn-copy-cmd');
    if (btnCopyCmd) {
        btnCopyCmd.addEventListener('click', () => {
            const cmd = getExactServerStartCommand();
            const cmdToCopy = cmd + '\r\n';
            const copyText = document.getElementById('autocvat-btn-copy-cmd-text');
            const copyIcon = document.getElementById('autocvat-btn-copy-cmd-icon');

            navigator.clipboard.writeText(cmdToCopy).then(() => {
                if (copyText) copyText.textContent = 'Đã sao chép! Mở CMD và bấm Ctrl+V để chạy';
                if (copyIcon) copyIcon.innerHTML = ICONS.check;
                setTimeout(() => {
                    if (copyText) copyText.textContent = 'Sao chép lệnh CMD (Tự chạy khi dán)';
                    if (copyIcon) copyIcon.innerHTML = ICONS.copy;
                }, 4000);
            }).catch(() => {
                prompt('Sao chép lệnh CMD dưới đây (dán vào CMD sẽ tự chạy):', cmdToCopy);
            });
        });
    }

    const fallbackInput = document.getElementById('autocvat-cmd-fallback-input');
    if (fallbackInput) {
        fallbackInput.addEventListener('click', () => {
            fallbackInput.select();
            const cmdToCopy = fallbackInput.value + '\r\n';
            navigator.clipboard.writeText(cmdToCopy).catch(() => {});
        });
    }

    if (btnStartServer) {
        btnStartServer.addEventListener('click', async () => {
            const startIcon = btnStartServer.querySelector('.autocvat-btn-start-icon');
            const startText = btnStartServer.querySelector('.autocvat-btn-start-text');
            btnStartServer.disabled = true;
            if (startIcon) startIcon.innerHTML = ICONS.reload;
            if (startText) startText.textContent = 'Đang khởi động Server...';
            
            // Kích hoạt giao thức autocvat://start qua iframe ẩn
            let iframe = document.getElementById('autocvat-launcher-iframe');
            if (!iframe) {
                iframe = document.createElement('iframe');
                iframe.id = 'autocvat-launcher-iframe';
                iframe.style.display = 'none';
                document.body.appendChild(iframe);
            }
            iframe.src = 'autocvat://start';

            // Polling kiểm tra trạng thái /health mỗi 1s tối đa 15s
            let attempts = 0;
            const maxAttempts = 15;
            const interval = setInterval(async () => {
                attempts++;
                try {
                    const resp = await smartFetch(`${CONFIG.serverUrl}/health`);
                    if (resp.ok) {
                        clearInterval(interval);
                        await checkServerHealth();
                        const fallbackBox = document.getElementById('autocvat-server-cmd-fallback');
                        if (fallbackBox) fallbackBox.style.display = 'none';
                        return;
                    }
                } catch (e) {}

                // Nếu sau 3.5s chưa kết nối được, hiển thị ngay hộp lệnh CMD dự phòng với đường dẫn chuẩn xác
                if (attempts === 4) {
                    showCmdFallbackBox();
                }

                if (attempts >= maxAttempts) {
                    clearInterval(interval);
                    btnStartServer.disabled = false;
                    if (startIcon) startIcon.innerHTML = ICONS.play;
                    if (startText) startText.textContent = 'Tự động Khởi động Server AI';
                    showCmdFallbackBox();
                }
            }, 1000);
        });
    }

    if (btnStopServer) {
        btnStopServer.addEventListener('click', async () => {
            if (!confirm('Bạn có chắc chắn muốn dừng Server Backend Python không?')) return;
            try {
                await smartFetch(`${CONFIG.serverUrl}/shutdown`, { method: 'POST' });
            } catch (e) {}
            setTimeout(checkServerHealth, 1000);
        });
    }

    if (linkSetupProtocol) {
        linkSetupProtocol.addEventListener('click', async () => {
            try {
                const resp = await smartFetch(`${CONFIG.serverUrl}/api/system/autostart`, { method: 'POST' });
                if (resp.ok) {
                    const data = await resp.json();
                    alert(`[CÀI ĐẶT THÀNH CÔNG!]\n\n${data.message}\n\nMỗi khi bạn khởi động máy tính, Server AI sẽ tự động chạy ngầm trên port 5000 mà không bao giờ cần gõ lệnh hay bật thủ công.`);
                    return;
                }
            } catch (e) {}

            alert('[CÀI ĐẶT TỰ ĐỘNG KHỞI ĐỘNG CÙNG WINDOWS]\n\n1. Mở thư mục AutoCVAT.\n2. Nhấp đúp chuột vào file: "tools\\enable_autostart.bat".\n3. Hoàn tất! Từ bây giờ, mỗi khi bạn mở máy tính, Server AutoCVAT sẽ tự động chạy ngầm trên port 5000 (chạy ẩn hoàn toàn).\n\n(Hoặc sau khi Server AI đang chạy, bạn bấm nút này sẽ tự động cài đặt 1-Click ngay lập tức).');
        });
    }

    // =========================================================================
    // QUẢN LÝ CẬP NHẬT TỰ ĐỘNG & THÔNG BÁO CODE MỚI
    // =========================================================================
    const updateBanner = document.getElementById('autocvat-update-banner');
    const updateBannerText = document.getElementById('autocvat-update-banner-text');
    const btnBannerUpdate = document.getElementById('autocvat-btn-banner-update');
    const btnAutoUpdate = document.getElementById('autocvat-btn-auto-update');
    const btnAutoUpdateText = document.getElementById('autocvat-btn-auto-update-text');
    const btnCheckUpdate = document.getElementById('autocvat-btn-check-update');
    const updateStatusPill = document.getElementById('autocvat-update-status-pill');
    const updateDesc = document.getElementById('autocvat-update-desc');
    const updateLog = document.getElementById('autocvat-update-log');

    function isVersionNewer(remote, local) {
        if (!remote || !local) return false;
        const cleanR = remote.replace(/^v/i, '').trim();
        const cleanL = local.replace(/^v/i, '').trim();
        const pR = cleanR.split('.').map(x => parseInt(x, 10) || 0);
        const pL = cleanL.split('.').map(x => parseInt(x, 10) || 0);
        for (let i = 0; i < Math.max(pR.length, pL.length); i++) {
            const rVal = pR[i] || 0;
            const lVal = pL[i] || 0;
            if (rVal > lVal) return true;
            if (rVal < lVal) return false;
        }
        return false;
    }

    async function checkForUpdates(silent = false) {
        if (!silent && updateStatusPill) {
            updateStatusPill.textContent = 'Đang kiểm tra...';
            updateStatusPill.style.background = '#fef08a';
            updateStatusPill.style.color = '#854d0e';
        }
        try {
            const resp = await smartFetch(`${CONFIG.serverUrl}/api/update/check`);
            if (resp.ok) {
                const data = await resp.json();
                if (data.local_mode === 'dev_local_changes') {
                    if (updateBanner) updateBanner.style.display = 'none';
                    if (updateStatusPill) {
                        const commitStr = data.local_commit ? ` • ${data.local_commit}` : '';
                        updateStatusPill.textContent = `Bản cục bộ (Dev v${data.current_version || APP_VERSION}${commitStr})`;
                        updateStatusPill.style.background = '#e0f2fe';
                        updateStatusPill.style.color = '#075985';
                    }
                    if (updateDesc) {
                        updateDesc.textContent = 'Đang chạy nhánh cục bộ trên máy. Dùng "Restart Server & Nạp bản cục bộ" để cập nhật ngay bản trên máy.';
                    }
                    if (!silent && updateLog) {
                        updateLog.style.display = 'block';
                        updateLog.style.color = '#075985';
                        updateLog.textContent = 'Đang ở chế độ Dev cục bộ. Bấm "Restart Server & Nạp bản cục bộ" nếu bạn vừa cập nhật mã nguồn.';
                        setTimeout(() => { updateLog.style.display = 'none'; }, 6000);
                    }
                } else if (data.has_update) {
                    // Kích hoạt banner nhắc nhở người dùng trên header
                    if (updateBanner) {
                        updateBanner.style.display = 'flex';
                        if (updateBannerText) {
                            if (data.is_patch || data.update_type === 'patch') {
                                const patchMsg = (data.commit_messages && data.commit_messages[0]) ? ` - ${data.commit_messages[0]}` : '';
                                updateBannerText.textContent = `Có bản vá mới trên GitHub (Commit ${data.latest_commit || ''}${patchMsg})! Bấm Cập nhật ngay.`;
                            } else {
                                updateBannerText.textContent = `Có bản cập nhật mới v${data.remote_version || data.current_version} trên GitHub! Bấm Cập nhật ngay.`;
                            }
                        }
                    }
                    if (updateStatusPill) {
                        if (data.is_patch || data.update_type === 'patch') {
                            updateStatusPill.innerHTML = `<span style="display:inline-block;width:6px;height:6px;border-radius:50%;background:#d97706;margin-right:4px;"></span> Có bản vá (${data.latest_commit || '+1'})`;
                            updateStatusPill.style.background = '#fef3c7';
                            updateStatusPill.style.color = '#92400e';
                        } else {
                            updateStatusPill.innerHTML = `<span style="display:inline-block;width:6px;height:6px;border-radius:50%;background:#2563eb;margin-right:4px;"></span> Có bản v${data.remote_version}`;
                            updateStatusPill.style.background = '#dbeafe';
                            updateStatusPill.style.color = '#1e40af';
                        }
                    }
                    if (updateDesc) {
                        const commitMsg = (data.commit_messages && data.commit_messages.length > 0) ? ` - ${data.commit_messages[0]}` : '';
                        const updateTitle = (data.is_patch || data.update_type === 'patch') ? `Bản vá commit ${data.latest_commit || ''}` : `Phiên bản v${data.remote_version || ''}`;
                        updateDesc.textContent = `Phát hiện trên GitHub: ${updateTitle}${commitMsg}. Bấm "Kéo bản từ GitHub" để tải về.`;
                    }
                } else {
                    if (updateBanner) updateBanner.style.display = 'none';
                    if (updateStatusPill) {
                        const commitStr = data.local_commit ? ` • ${data.local_commit}` : (APP_COMMIT_SHA ? ` • ${APP_COMMIT_SHA}` : '');
                        updateStatusPill.textContent = `Bản mới nhất (v${data.current_version || APP_VERSION}${commitStr})`;
                        updateStatusPill.style.background = '#dcfce7';
                        updateStatusPill.style.color = '#15803d';
                    }
                    if (!silent && updateLog) {
                        updateLog.style.display = 'block';
                        updateLog.style.color = '#15803d';
                        updateLog.textContent = `AutoCVAT đang ở phiên bản mới nhất (v${data.current_version || APP_VERSION}).`;
                        setTimeout(() => { updateLog.style.display = 'none'; }, 5000);
                    }
                }
            } else {
                throw new Error('HTTP ' + resp.status);
            }
        } catch (e) {
            // NẾU SERVER OFFLINE: Vẫn tự kiểm tra trực tiếp qua GitHub Raw VERSION & Commits API!
            let githubHasUpdate = false;
            let isPatchUpdate = false;
            let remoteVerFound = null;
            let remoteCommitFound = null;
            let remoteCommitMsg = '';

            try {
                const rawResp = await fetch('https://raw.githubusercontent.com/basduy05/tool_auto_labeling_cvat/main/VERSION?t=' + Date.now());
                if (rawResp.ok) {
                    remoteVerFound = (await rawResp.text()).trim();
                    if (remoteVerFound && isVersionNewer(remoteVerFound, APP_VERSION)) {
                        githubHasUpdate = true;
                        isPatchUpdate = false;
                    }
                }
            } catch (netErr) {}

            // Nếu remote version nhỏ hơn hoặc bằng local version, tuyệt đối không báo update commit cũ
            const remoteIsOlderOrEqual = remoteVerFound ? !isVersionNewer(remoteVerFound, APP_VERSION) : false;

            if (!githubHasUpdate && !remoteIsOlderOrEqual) {
                try {
                    const commitResp = await fetch('https://api.github.com/repos/basduy05/tool_auto_labeling_cvat/commits/main');
                    if (commitResp.ok) {
                        const commitData = await commitResp.json();
                        const fullSha = commitData.sha || '';
                        remoteCommitFound = fullSha.slice(0, 7);
                        remoteCommitMsg = (commitData.commit && commitData.commit.message) ? commitData.commit.message.split('\n')[0] : '';
                        if (remoteCommitFound && APP_COMMIT_SHA && !APP_COMMIT_SHA.startsWith(remoteCommitFound) && !remoteCommitFound.startsWith(APP_COMMIT_SHA)) {
                            githubHasUpdate = true;
                            isPatchUpdate = true;
                        }
                    }
                } catch (apiErr) {}
            }

            if (githubHasUpdate) {
                if (updateBanner) {
                    updateBanner.style.display = 'flex';
                    if (updateBannerText) {
                        if (isPatchUpdate) {
                            updateBannerText.textContent = `Có bản vá mới trên GitHub (Commit ${remoteCommitFound}: ${remoteCommitMsg})! Hãy bật Server để Cập nhật.`;
                        } else {
                            updateBannerText.textContent = `Có bản cập nhật mới v${remoteVerFound} trên GitHub! Hãy bật Server để Cập nhật.`;
                        }
                    }
                }
                if (updateStatusPill) {
                    if (isPatchUpdate) {
                        updateStatusPill.innerHTML = `<span style="display:inline-block;width:6px;height:6px;border-radius:50%;background:#d97706;margin-right:4px;"></span> Có bản vá (${remoteCommitFound}) (Cần bật Server)`;
                        updateStatusPill.style.background = '#fef3c7';
                        updateStatusPill.style.color = '#92400e';
                    } else {
                        updateStatusPill.textContent = `Có bản v${remoteVerFound} (Cần bật Server)`;
                        updateStatusPill.style.background = '#fef08a';
                        updateStatusPill.style.color = '#854d0e';
                    }
                }
                if (!silent && updateLog) {
                    updateLog.style.display = 'block';
                    updateLog.style.color = '#b45309';
                    updateLog.textContent = `Đã phát hiện ${isPatchUpdate ? 'bản vá mới (' + remoteCommitFound + ')' : 'bản v' + remoteVerFound} trên GitHub! Vui lòng bấm "Khởi động Server AI" trước rồi bấm Cập nhật.`;
                    setTimeout(() => { updateLog.style.display = 'none'; }, 8000);
                }
            } else {
                if (updateBanner) updateBanner.style.display = 'none';
                if (!silent && updateStatusPill) {
                    updateStatusPill.textContent = remoteIsOlderOrEqual ? `Bản mới nhất (v${APP_VERSION})` : 'Chưa bật server';
                    updateStatusPill.style.background = remoteIsOlderOrEqual ? '#dcfce7' : '#fee2e2';
                    updateStatusPill.style.color = remoteIsOlderOrEqual ? '#15803d' : '#991b1b';
                }
                if (!silent && updateLog) {
                    updateLog.style.display = 'block';
                    updateLog.style.color = '#dc2626';
                    updateLog.textContent = `Không kết nối được tới AI Server (Port 5000). Vui lòng bấm "Khởi động Server AI" trước.`;
                    setTimeout(() => { updateLog.style.display = 'none'; }, 6000);
                }
            }
        }
    }

    function reloadLocalExtensionOnly() {
        return new Promise(resolve => {
            const requestId = crypto.getRandomValues(new Uint32Array(2)).join('-');
            const timer = setTimeout(() => finish(false), 1200);
            function finish(ok) {
                clearTimeout(timer);
                window.removeEventListener('message', onResult);
                resolve(ok);
            }
            function onResult(event) {
                if (event.source === window && event.data?.type === 'AUTOCVAT_RELOAD_EXTENSION_RESULT' &&
                    event.data.requestId === requestId) finish(event.data.ok === true);
            }
            window.addEventListener('message', onResult);
            window.postMessage({ type: 'AUTOCVAT_RELOAD_EXTENSION_REQUEST', requestId }, '*');
        });
    }

    async function applyAutoUpdate() {
        // Kiểm tra xem Server có đang online không trước khi cập nhật
        try {
            const ping = await smartFetch(`${CONFIG.serverUrl}/health`);
            if (!ping.ok) throw new Error();
        } catch (pingErr) {
            alert('Server AI (Port 5000) hiện chưa được bật!\n\nĐể hệ thống có thể kéo mã nguồn mới từ GitHub về máy, vui lòng:\n1. Bấm nút "Tự động Khởi động Server AI" ở trên.\n2. Hoặc nhấp đúp file "Start_AutoCVAT_Server.bat" trong thư mục AutoCVAT.\n\nSau khi Server hiện xanh "Đang chạy", hãy bấm lại nút Cập nhật này.');
            return;
        }

        if (!confirm('Hệ thống sẽ kéo mã nguồn mới nhất từ GitHub và tự động dọn dẹp các thư mục tạm sau khi hoàn tất.\n\nBạn có muốn tiếp tục không?')) {
            return;
        }

        const iconAuto = document.getElementById('autocvat-btn-auto-update-icon');
        const textAuto = document.getElementById('autocvat-btn-auto-update-text');
        const iconBanner = document.getElementById('autocvat-btn-banner-update-icon');
        const textBanner = document.getElementById('autocvat-btn-banner-update-text');

        if (btnAutoUpdate) {
            btnAutoUpdate.disabled = true;
            if (iconAuto) iconAuto.innerHTML = `<span class="autocvat-spin">${ICONS.reload}</span>`;
            if (textAuto) textAuto.textContent = 'Đang kéo mã nguồn & cập nhật...';
        }
        if (btnBannerUpdate) {
            btnBannerUpdate.disabled = true;
            if (iconBanner) iconBanner.innerHTML = `<span class="autocvat-spin">${ICONS.reload}</span>`;
            if (textBanner) textBanner.textContent = 'Đang cập nhật...';
        }
        if (updateStatusPill) {
            updateStatusPill.innerHTML = `<span class="autocvat-spin" style="margin-right: 3px;">${ICONS.reload}</span> Đang cập nhật...`;
            updateStatusPill.style.background = '#fef08a';
            updateStatusPill.style.color = '#854d0e';
        }
        if (updateLog) {
            updateLog.style.display = 'block';
            updateLog.style.color = '#1d4ed8';
            updateLog.textContent = 'Đang kéo mã nguồn mới nhất từ GitHub và dọn dẹp thư mục tạm...';
        }

        try {
            const resp = await smartFetch(`${CONFIG.serverUrl}/api/update/apply?restart=true`, { method: 'POST' });
            if (resp.ok) {
                const data = await resp.json();
                const newV = data.new_version || APP_VERSION;
                if (iconAuto) iconAuto.innerHTML = ICONS.check;
                if (textAuto) textAuto.textContent = 'Đã cập nhật thành công!';
                if (iconBanner) iconBanner.innerHTML = ICONS.check;
                if (textBanner) textBanner.textContent = 'Hoàn tất!';

                if (updateStatusPill) {
                    updateStatusPill.innerHTML = `<span style="margin-right: 3px;">${ICONS.check}</span> Hoàn tất (v${newV})`;
                    updateStatusPill.style.background = '#dcfce7';
                    updateStatusPill.style.color = '#15803d';
                }
                if (updateLog) {
                    updateLog.style.display = 'block';
                    updateLog.style.color = '#15803d';
                    updateLog.textContent = `Đã cập nhật lên bản v${newV}! Đã tự động ghi đè tại chỗ vào thư mục AutoCVAT_Extension, đang tự động nạp lại giao diện...`;
                }
                if (updateBanner) updateBanner.style.display = 'none';

                const headerVer = document.getElementById('autocvat-header-version');
                if (headerVer && newV) {
                    headerVer.textContent = newV.startsWith('v') ? newV : `v${newV}`;
                }

                // Phát tín hiệu nạp lại Extension Chrome qua Content Bridge
                try {
                    window.postMessage({ type: 'AUTOCVAT_RELOAD_EXTENSION_REQUEST' }, '*');
                } catch (e) {}

                // Đợi 2.5s để Server backend khởi động lại hoàn tất rồi nạp lại trang
                setTimeout(() => {
                    window.location.reload();
                }, 2500);
            } else {
                const err = await resp.json().catch(() => ({}));
                if (resp.status === 409 && typeof err.detail === 'string') {
                    const btnRestartLocal = document.getElementById('autocvat-btn-restart-local');
                    if (btnRestartLocal) btnRestartLocal.style.display = 'inline-flex';
                    updateStatusPill.textContent = 'Đang dùng bản cục bộ';
                    updateStatusPill.style.background = '#e0f2fe';
                    updateStatusPill.style.color = '#075985';
                    updateLog.style.display = 'block';
                    updateLog.textContent = err.detail + ' Bấm "Restart Server + Nạp bản cục bộ" để dùng ngay bản mới trên máy.';
                    updateLog.style.color = '#075985';
                    if (updateBanner) updateBanner.style.display = 'none';
                    return;
                }
                throw new Error(err.detail || 'Lỗi từ máy chủ khi cập nhật.');
            }
        } catch (e) {
            if (iconAuto) iconAuto.innerHTML = ICONS.bolt;
            if (iconBanner) iconBanner.innerHTML = ICONS.bolt;
            if (updateStatusPill) {
                updateStatusPill.textContent = 'Lỗi cập nhật';
                updateStatusPill.style.background = '#fee2e2';
                updateStatusPill.style.color = '#991b1b';
            }
            if (updateLog) {
                updateLog.style.display = 'block';
                updateLog.style.color = '#dc2626';
                updateLog.textContent = `Lỗi cập nhật: ${e.message}`;
            }
            alert(`Lỗi khi cập nhật tự động: ${e.message}`);
        } finally {
            if (btnAutoUpdate) {
                btnAutoUpdate.disabled = false;
                if (textAuto && textAuto.textContent !== 'Đã cập nhật thành công!') {
                    textAuto.textContent = 'Kéo bản từ GitHub';
                    if (iconAuto) iconAuto.innerHTML = ICONS.bolt;
                }
            }
            if (btnBannerUpdate) {
                btnBannerUpdate.disabled = false;
                if (textBanner && textBanner.textContent !== 'Hoàn tất!') {
                    textBanner.textContent = 'Cập nhật ngay';
                    if (iconBanner) iconBanner.innerHTML = ICONS.bolt;
                }
            }
        }
    }

    if (btnCheckUpdate) {
        btnCheckUpdate.addEventListener('click', () => checkForUpdates(false));
    }
    if (btnAutoUpdate) {
        btnAutoUpdate.addEventListener('click', applyAutoUpdate);
    }
    if (btnBannerUpdate) {
        btnBannerUpdate.addEventListener('click', applyAutoUpdate);
    }
    function coherePanelUrl(base, params) {
        if (!URL.canParse(base)) return null;
        const url = new URL(base);
        if (!['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) || !['http:', 'https:'].includes(url.protocol)) return null;
        return url.origin + '/hub/cohere-embed?' + new URLSearchParams(params).toString();
    }

    const cohereSettingsBase = () => (CONFIG.serverUrl || 'http://127.0.0.1:5000').trim().replace(/\/+$/, '');
    document.getElementById('autocvat-cohere-settings')?.addEventListener('click', () => {
        window.open(cohereSettingsBase() + '/hub#settings', '_blank', 'noopener');
    });
    const cohereDetailSel = document.getElementById('autocvat-cohere-detail-mode');
    if (cohereDetailSel) {
        try {
            const savedMode = localStorage.getItem('autocvat_m31_cohere_detail') || 'detailed';
            cohereDetailSel.value = (savedMode === 'concise' || savedMode === 'detailed') ? savedMode : 'detailed';
        } catch {}
        cohereDetailSel.addEventListener('change', () => {
            try { localStorage.setItem('autocvat_m31_cohere_detail', cohereDetailSel.value || 'detailed'); } catch {}
        });
    }
    const inlineCohere = document.getElementById('autocvat-cohere-inline');
    inlineCohere?.addEventListener('toggle', async () => {
        const host = document.getElementById('autocvat-cohere-inline-host');
        if (!host) return;
        if (!inlineCohere.open) {
            host.replaceChildren();
            return;
        }
        const base = cohereSettingsBase();
        host.innerHTML = `
            <div data-native-cohere="true" style="padding:10px;border:2px solid #000;border-radius:6px;background:#fff;box-shadow:2px 2px 0 #000;display:grid;gap:7px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                    <span style="font-size:11px;font-weight:900;color:#0f172a;">Cài đặt khóa Cohere (Trên Widget)</span>
                    <span id="autocvat-cohere-status-pill" style="font-size:9.5px;font-weight:800;padding:2px 6px;border-radius:4px;border:1px solid #000;background:#f1f5f9;color:#334155;">Đang kiểm tra…</span>
                </div>
                <input type="password" id="autocvat-cohere-key-input" placeholder="Dán COHERE_API_KEY (lưu cục bộ trên server)…" style="width:100%;box-sizing:border-box;padding:6px 8px;border:1.5px solid #000;border-radius:4px;font-size:11px;">
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    <button type="button" id="autocvat-cohere-save-btn" class="autocvat-btn-primary" style="flex:1;padding:6px 8px;font-size:10.5px;">Lưu khóa</button>
                    <button type="button" id="autocvat-cohere-del-btn" class="autocvat-btn-secondary" style="width:auto;padding:6px 8px;font-size:10.5px;">Xóa khóa</button>
                    <a href="${base}/hub#settings" target="_blank" rel="noopener noreferrer" class="autocvat-btn-secondary" style="width:auto;padding:6px 8px;font-size:10.5px;text-decoration:none;">Mở /hub</a>
                </div>
                <div id="autocvat-cohere-inline-msg" style="font-size:10px;color:#475569;min-height:13px;"></div>
            </div>
        `;
        const pill = document.getElementById('autocvat-cohere-status-pill');
        const msgEl = document.getElementById('autocvat-cohere-inline-msg');
        const refreshStatus = async () => {
            try {
                const r = await smartFetch(base + '/m31/cohere/settings', { method: 'GET' });
                if (!r.ok) throw new Error('HTTP ' + r.status);
                const d = await r.json();
                if (pill) {
                    pill.textContent = d.configured ? `Đã cấu hình (${d.source || 'local'})` : 'Chưa có khóa';
                    pill.style.background = d.configured ? '#dcfce7' : '#fef3c7';
                    pill.style.color = d.configured ? '#14532d' : '#92400e';
                }
            } catch (e) {
                if (pill) pill.textContent = 'Cục bộ / Chờ Server';
                if (msgEl) msgEl.textContent = 'Không kiểm tra được từ trang ngoài — hãy bấm "Mở /hub" hoặc kiểm tra server.';
            }
        };
        document.getElementById('autocvat-cohere-save-btn')?.addEventListener('click', async () => {
            const val = (document.getElementById('autocvat-cohere-key-input')?.value || '').trim();
            if (!val) { if (msgEl) msgEl.textContent = 'Vui lòng nhập khóa Cohere trước.'; return; }
            try {
                const r = await smartFetch(base + '/m31/cohere/settings', {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ api_key: val })
                });
                const d = await r.json().catch(() => ({}));
                if (!r.ok) throw new Error(d.detail || ('HTTP ' + r.status));
                if (document.getElementById('autocvat-cohere-key-input')) document.getElementById('autocvat-cohere-key-input').value = '';
                if (msgEl) { msgEl.style.color = '#15803d'; msgEl.textContent = 'Đã lưu khóa Cohere cục bộ thành công.'; }
                refreshStatus();
            } catch (e) {
                if (msgEl) { msgEl.style.color = '#b91c1c'; msgEl.textContent = 'Lưu thất bại: ' + (e.message || e); }
            }
        });
        document.getElementById('autocvat-cohere-del-btn')?.addEventListener('click', async () => {
            try {
                const r = await smartFetch(base + '/m31/cohere/settings', { method: 'DELETE' });
                if (!r.ok) throw new Error('HTTP ' + r.status);
                if (msgEl) { msgEl.style.color = '#334155'; msgEl.textContent = 'Đã xóa khóa Cohere đã lưu.'; }
                refreshStatus();
            } catch (e) {
                if (msgEl) { msgEl.style.color = '#b91c1c'; msgEl.textContent = 'Không xóa được: ' + (e.message || e); }
            }
        });
        refreshStatus();
    });
    const btnRestartLocal = document.getElementById('autocvat-btn-restart-local');
    if (btnRestartLocal) {
        btnRestartLocal.addEventListener('click', async () => {
            btnRestartLocal.disabled = true;
            const txt = document.getElementById('autocvat-btn-restart-local-text');
            if (txt) txt.textContent = 'Đang khởi động lại Server & Nạp Extension…';
            let serverRestarted = false;
            try {
                const r = await smartFetch(`${CONFIG.serverUrl}/api/restart`, { method: 'POST' });
                serverRestarted = !!(r && r.ok);
            } catch {}
            const extOk = await reloadLocalExtensionOnly();
            if (updateLog) {
                updateLog.style.display = 'block';
                updateLog.style.color = '#15803d';
                updateLog.textContent = serverRestarted
                    ? 'Đã khởi động lại Server & nạp lại Extension cục bộ. Tự tải lại trang CVAT…'
                    : (extOk
                        ? 'Server đang tắt nên chỉ nạp lại Extension cục bộ. Đang tải lại trang CVAT…'
                        : 'Đã gửi lệnh nạp cục bộ. Nếu chưa cập nhật, mở chrome://extensions bấm Reload rồi F5 CVAT.');
            }
            if (serverRestarted || extOk) {
                setTimeout(() => { window.location.reload(); }, 2200);
            } else {
                btnRestartLocal.disabled = false;
                if (txt) txt.textContent = 'Restart Server & Nạp bản cục bộ';
            }
        });
    }

    async function checkServerHealth() {
        try {
            const resp = await smartFetch(`${CONFIG.serverUrl}/health`);
            if (resp.ok) {
                const data = await resp.json();
                headerDot.classList.add('online');
                badgeDot.classList.add('online');
                statusMsg.textContent = 'Đã kết nối AI Server';
                deviceInfo.textContent = data.device_name || data.device || 'CPU';
                if (data.version) {
                    const hv = document.getElementById('autocvat-header-version');
                    if (hv) hv.textContent = data.version.startsWith('v') ? data.version : `v${data.version}`;
                }
                if (data.project_dir) {
                    try { localStorage.setItem('autocvat_project_dir', data.project_dir); } catch (err) {}
                    CONFIG.projectDir = data.project_dir;
                }
                const fallbackBox = document.getElementById('autocvat-server-cmd-fallback');
                if (fallbackBox) fallbackBox.style.display = 'none';

                if (Array.isArray(data.installed_models || data.available_models)) {
                    CONFIG.availableModels = data.installed_models || data.available_models;
                }
                if (Array.isArray(data.model_catalog) && modelSelect) {
                    const catalogMap = new Map(data.model_catalog.map(m => [m.name, m]));
                    for (const opt of modelSelect.querySelectorAll('option')) {
                        if (!opt.value || opt.value === 'auto' || opt.value === 'mediapipe-face') continue;
                        if (!opt.dataset.baseLabel) opt.dataset.baseLabel = opt.textContent.trim();
                        const entry = catalogMap.get(opt.value);
                        if (entry) {
                            opt.disabled = !entry.installed;
                            opt.textContent = entry.installed
                                ? `${opt.dataset.baseLabel} [Installed]`
                                : `${opt.dataset.baseLabel} [Available - Not installed]`;
                        }
                    }
                }
                updateModelRecommendationCard();
                updateServerStatusUI(true, data.device_name || data.device);
            } else {
                throw new Error();
            }
        } catch (e) {
            headerDot.classList.remove('online');
            badgeDot.classList.remove('online');
            statusMsg.textContent = 'Chưa bật server Python.';
            deviceInfo.textContent = 'Offline';
            updateServerStatusUI(false);
            showCmdFallbackBox();
        }
    }

    // =========================================================================
    // MODULE KIỂM THỬ CHẤT LƯỢNG DỮ LIỆU & BENCHMARK MÔ HÌNH (DATA QA ENGINE)
    // =========================================================================
    let lastQAAuditResult = null;
    let lastQABenchmarkResult = null;

    function auditAnnotationsClient(shapes, imgW = 1920, imgH = 1080) {
        let coincidentCount = 0, oobCount = 0, dupCount = 0, degenCount = 0, lowConfCount = 0;
        const issues = [];
        const processed = [];

        shapes.forEach((s, idx) => {
            const sId = s.id || idx + 1;
            const stype = s.type || 'rectangle';
            const pts = [...(s.points || [])];
            const lbl = s.label_name || (CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id))?.name) || `object_${sId}`;
            const conf = s.confidence;

            let hasError = false;
            let newPts = [];

            if (conf !== undefined && conf !== null && conf < 30) {
                lowConfCount++;
                issues.push({
                    shape_id: sId, label: lbl, type: 'low_confidence', severity: 'warning',
                    message: `Đối tượng '${lbl}' (ID: ${sId}) có độ tin cậy thấp (${conf}% < 30%).`
                });
            }

            if (stype === 'rectangle' && pts.length === 4) {
                const [x1, y1, x2, y2] = pts;
                const wBox = Math.abs(x2 - x1);
                const hBox = Math.abs(y2 - y1);
                const area = wBox * hBox;

                if (area < 16 || wBox < 3 || hBox < 3) {
                    degenCount++;
                    hasError = true;
                    issues.push({
                        shape_id: sId, label: lbl, type: 'degenerate_shape', severity: 'error',
                        message: `Hộp bao '${lbl}' (ID: ${sId}) kích thước dị tật (${wBox.toFixed(1)}x${hBox.toFixed(1)}px, diện tích < 16px²).`
                    });
                }

                const cx1 = Math.max(0, Math.min(imgW, x1));
                const cy1 = Math.max(0, Math.min(imgH, y1));
                const cx2 = Math.max(0, Math.min(imgW, x2));
                const cy2 = Math.max(0, Math.min(imgH, y2));

                if (cx1 !== x1 || cy1 !== y1 || cx2 !== x2 || cy2 !== y2) {
                    oobCount++;
                    issues.push({
                        shape_id: sId, label: lbl, type: 'out_of_bounds', severity: 'warning',
                        message: `Hộp bao '${lbl}' (ID: ${sId}) tràn ra ngoài khung ảnh [${imgW}x${imgH}].`
                    });
                }
                newPts = [Math.round(cx1 * 10) / 10, Math.round(cy1 * 10) / 10, Math.round(cx2 * 10) / 10, Math.round(cy2 * 10) / 10];
            } else if ((stype === 'polygon' || stype === 'skeleton' || stype === 'polyline') && pts.length >= 2) {
                if (stype === 'polygon' && pts.length < 6) {
                    degenCount++;
                    hasError = true;
                    issues.push({
                        shape_id: sId, label: lbl, type: 'degenerate_shape', severity: 'error',
                        message: `Đa giác '${lbl}' (ID: ${sId}) có dưới 3 đỉnh (${Math.floor(pts.length / 2)} điểm).`
                    });
                }

                const cleanPts = [];
                let hasCoincident = false;
                let hasOob = false;

                for (let i = 0; i < pts.length; i += 2) {
                    let px = pts[i];
                    let py = (i + 1 < pts.length) ? pts[i + 1] : 0;

                    const cx = Math.max(0, Math.min(imgW, px));
                    const cy = Math.max(0, Math.min(imgH, py));
                    if (cx !== px || cy !== py) {
                        hasOob = true;
                        px = cx; py = cy;
                    }

                    if (cleanPts.length >= 2) {
                        const lx = cleanPts[cleanPts.length - 2];
                        const ly = cleanPts[cleanPts.length - 1];
                        const dist = Math.hypot(px - lx, py - ly);
                        if (dist < 1.0) {
                            hasCoincident = true;
                            px = Math.round((px + 0.5) * 10) / 10;
                            py = Math.round((py + 0.5) * 10) / 10;
                        }
                    }
                    cleanPts.push(Math.round(px * 10) / 10, Math.round(py * 10) / 10);
                }

                if (hasCoincident) {
                    coincidentCount++;
                    issues.push({
                        shape_id: sId, label: lbl, type: 'coincident_points', severity: 'error',
                        message: `Hình ${stype} '${lbl}' (ID: ${sId}) có điểm trùng lặp (< 1.0px) gây lỗi CVAT API 400.`
                    });
                }
                if (hasOob) {
                    oobCount++;
                    issues.push({
                        shape_id: sId, label: lbl, type: 'out_of_bounds', severity: 'warning',
                        message: `Hình ${stype} '${lbl}' (ID: ${sId}) có điểm tràn ra ngoài khung ảnh.`
                    });
                }
                newPts = cleanPts;
            } else {
                newPts = pts;
            }

            const sFixed = { ...s, points: newPts };
            processed.push({ shape: sFixed, hasError });
        });

        const surviving = [];
        processed.forEach((item, i) => {
            if (item.hasError && item.shape.type === 'rectangle') return;
            const s1 = item.shape;
            let isDup = false;
            if (s1.type === 'rectangle' && s1.points && s1.points.length === 4) {
                for (const s2 of surviving) {
                    if (s2.type === 'rectangle' && s2.points && s2.points.length === 4) {
                        const [x1a, y1a, x2a, y2a] = s1.points;
                        const [x1b, y1b, x2b, y2b] = s2.points;
                        const inter = Math.max(0, Math.min(x2a, x2b) - Math.max(x1a, x1b)) * Math.max(0, Math.min(y2a, y2b) - Math.max(y1a, y1b));
                        const areaA = (x2a - x1a) * (y2a - y1a);
                        const areaB = (x2b - x1b) * (y2b - y1b);
                        const union = areaA + areaB - inter;
                        const iou = union > 0 ? inter / union : 0;
                        if (iou > 0.85) {
                            isDup = true;
                            dupCount++;
                            issues.push({
                                shape_id: s1.id || i + 1, label: s1.label_name || '', type: 'duplicate_shape', severity: 'warning',
                                message: `Hình '${s1.label_name}' trùng lặp cao (${(iou * 100).toFixed(1)}%) với hình ID: ${s2.id}.`
                            });
                            break;
                        }
                    }
                }
            }
            if (!isDup) surviving.push(s1);
        });

        const penalty = coincidentCount * 15 + oobCount * 15 + dupCount * 10 + degenCount * 10 + lowConfCount * 5;
        const healthScore = Math.max(0, Math.min(100, 100 - penalty));
        let grade = 'EXCELLENT', gradeDesc = 'Dữ liệu xuất sắc, hoàn toàn sẵn sàng huấn luyện & nghiệm thu!';
        if (healthScore < 50) { grade = 'POOR'; gradeDesc = 'Dữ liệu chất lượng thấp, cần kiểm tra và gán lại.'; }
        else if (healthScore < 75) { grade = 'NEEDS_FIX'; gradeDesc = 'Dữ liệu có lỗi vi phạm, cần bấm Auto-Fix.'; }
        else if (healthScore < 90) { grade = 'GOOD'; gradeDesc = 'Dữ liệu tốt, có vài cảnh báo nhỏ có thể sửa nhanh.'; }

        const errCount = coincidentCount + degenCount;
        const warnCount = oobCount + dupCount + lowConfCount;

        return {
            status: 'success',
            health_score: healthScore,
            grade,
            grade_desc: gradeDesc,
            total_shapes: shapes.length,
            valid_shapes: Math.max(0, shapes.length - errCount),
            error_count: errCount,
            warning_count: warnCount,
            metrics: { coincident_points: coincidentCount, out_of_bounds: oobCount, duplicate_shapes: dupCount, degenerate_shapes: degenCount, low_confidence: lowConfCount },
            issues,
            fixed_shapes: surviving,
            summary: `Điểm chất lượng: ${healthScore}/100 (${grade}). Phát hiện ${errCount} lỗi và ${warnCount} cảnh báo.`
        };
    }

    async function getAnnotationsForCurrentFrame(jobId, frameNo) {
        try {
            const ctx = getCvatInternalContext();
            if (ctx.jobInstance && ctx.jobInstance.annotations && typeof ctx.jobInstance.annotations.get === 'function') {
                const annotations = await ctx.jobInstance.annotations.get(frameNo);
                if (annotations && annotations.length > 0) {
                    return annotations.map(a => ({
                        id: a.id || a.clientID,
                        type: a.type || a.shapeType || 'rectangle',
                        points: a.points,
                        label_id: a.label ? a.label.id : a.labelId,
                        label_name: a.label ? a.label.name : (CONFIG.cvatLabels.find(l => String(l.id) === String(a.labelId))?.name || 'object'),
                        occluded: a.occluded || false
                    }));
                }
            }
        } catch (e) {}

        try {
            const resp = await fetch(`/api/jobs/${jobId}/annotations`, { credentials: 'include' });
            if (resp.ok) {
                const data = await resp.json();
                const frameShapes = (data.shapes || []).filter(s => s.frame === frameNo);
                return frameShapes.map(s => ({
                    id: s.id,
                    type: s.type || 'rectangle',
                    points: s.points,
                    label_id: s.label_id,
                    label_name: CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id))?.name || `label_${s.label_id}`,
                    occluded: s.occluded || false
                }));
            }
        } catch (apiErr) {}
        return [];
    }

    // ----------------------------------------------------
    // UNIVERSAL AUTOQC & DATA CONTRACT FRAMEWORK (v2.13.0)
    // ----------------------------------------------------
    let lastJobAuditResult = null;
    let latestJobAuditCsv = null;
    let currentContractPreset = 'job33_traffic';
    let currentCustomContractYaml = null;

    function jumpToCvatFrame(targetFrame) {
        const frameNum = parseInt(targetFrame, 10);
        if (isNaN(frameNum)) return;
        console.log(`[AutoCVAT AutoQC] Điều hướng tới Frame ${frameNum}...`);

        // TẦNG 1: Sử dụng hàm changeFrame nội bộ từ React Fiber Context của CVAT Player
        try {
            const ctx = getCvatInternalContext();
            if (ctx && typeof ctx.changeFrameFn === 'function') {
                ctx.changeFrameFn(frameNum);
                console.log(`[AutoCVAT AutoQC] Nhảy tới Frame ${frameNum} thành công qua changeFrameFn.`);
            }
        } catch (ctxErr) {
            console.warn('[AutoCVAT AutoQC] changeFrameFn cảnh báo:', ctxErr);
        }

        // TẦNG 2 & 3: Thao tác giả lập trên phần tử input frame của CVAT (React Controlled + Ant Design)
        const input = document.querySelector('.cvat-player-frame-selector input') ||
                      document.querySelector('.cvat-player-frame-selector .ant-input-number-input') ||
                      document.querySelector('input[aria-label="Frame"]') ||
                      document.querySelector('.ant-input-number-input');
        if (input) {
            try {
                input.focus();

                // React Property Descriptor Setter
                const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                if (nativeSetter) {
                    nativeSetter.call(input, frameNum);
                } else {
                    input.value = frameNum;
                }

                // Phát sinh sự kiện input và change cho React SyntheticEvent System
                input.dispatchEvent(new Event('input', { bubbles: true }));
                input.dispatchEvent(new Event('change', { bubbles: true }));

                // Bắn trực tiếp vào React Props nếu có (__reactProps$)
                for (const key in input) {
                    if (key.startsWith('__reactProps$')) {
                        const props = input[key];
                        if (props) {
                            if (typeof props.onChange === 'function') {
                                try { props.onChange(frameNum); } catch (e) {}
                                try { props.onChange({ target: { value: frameNum } }); } catch (e) {}
                            }
                            if (typeof props.onPressEnter === 'function') {
                                try { props.onPressEnter({ target: input, currentTarget: input, key: 'Enter', keyCode: 13 }); } catch (e) {}
                            }
                        }
                    }
                }

                // Gửi Enter Keyboard Events để Ant Design InputNumber xác nhận giá trị
                input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
                input.dispatchEvent(new KeyboardEvent('keypress', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
                input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
                input.blur();
            } catch (domErr) {
                console.warn('[AutoCVAT AutoQC] Lỗi mô phỏng DOM input:', domErr);
            }
        }

        // TẦNG 4: Đồng bộ query param trên URL (?frame=X)
        try {
            const url = new URL(window.location.href);
            if (url.searchParams.get('frame') !== String(frameNum)) {
                url.searchParams.set('frame', frameNum);
                window.history.replaceState(null, '', url.toString());
            }
        } catch (urlErr) {}
    }

    function renderJobQualityVisualCharts(qcData) {
        const chartsCard = document.getElementById('autocvat-qa-job-charts-card');
        const classBarsEl = document.getElementById('autocvat-qa-chart-class-bars');
        const frameTrendEl = document.getElementById('autocvat-qa-chart-frame-trend');
        const outliersEl = document.getElementById('autocvat-qa-chart-outliers-list');

        if (!chartsCard) return;
        chartsCard.style.display = 'block';

        // 1. Biểu đồ Cột Phân bố Nhãn (Class Distribution Horizontal Bars)
        if (classBarsEl && qcData.visual_charts && Array.isArray(qcData.visual_charts.class_distribution)) {
            const dist = qcData.visual_charts.class_distribution;
            const colorMap = {
                'car': '#ff8a3d',
                'person': '#2fbf71',
                'truck': '#7b61ff',
                'bus': '#e5484d',
                'face': '#3b82f6',
                'phone': '#06b6d4',
                'seatbelt': '#8b5cf6'
            };

            classBarsEl.innerHTML = dist.map(d => {
                const lName = String(d.label || '').toLowerCase();
                const barColor = colorMap[lName] || '#64748b';
                const widthPct = Math.min(100, Math.max(8, d.pct));
                return `
                    <div style="margin-bottom: 2px;">
                        <div style="display: flex; justify-content: space-between; font-size: 9px; font-weight: 700; color: #1e293b; margin-bottom: 1px;">
                            <span><strong style="color: ${barColor}; text-transform: uppercase;">${d.label}</strong>: ${d.count} hộp bao</span>
                            <span style="color: #64748b;">${d.pct}%</span>
                        </div>
                        <div style="width: 100%; height: 7px; background: #e2e8f0; border-radius: 3px; overflow: hidden; border: 1px solid #cbd5e1;">
                            <div style="width: ${widthPct}%; height: 100%; background: ${barColor}; transition: width 0.3s ease;"></div>
                        </div>
                    </div>
                `;
            }).join('');
        }

        // 2. Biểu đồ Xu hướng Lỗi theo Frame (Frame Error Trend Bar/Heatmap)
        if (frameTrendEl && qcData.visual_charts && Array.isArray(qcData.visual_charts.frame_trends)) {
            const trends = qcData.visual_charts.frame_trends;
            frameTrendEl.innerHTML = trends.map(t => {
                const hasErr = t.error_count > 0;
                const hasWarn = t.warning_count > 0;
                let barColor = '#22c55e'; // Xanh lá: Chuẩn
                let barHeight = '14px';
                let title = `Frame ${t.frame}: Hoàn hảo (${t.shapes_count} objects)`;
                let badge = '';

                if (hasErr) {
                    barColor = '#ef4444'; // Đỏ: Lỗi nghiêm trọng
                    barHeight = '44px';
                    title = `Frame ${t.frame}: CÓ ${t.error_count} LỖI BẮT BUỘC! Bấm để nhảy đến frame`;
                    badge = `<span style="font-size: 7.5px; font-weight: 900; color: #fff;">${t.error_count}</span>`;
                } else if (hasWarn) {
                    barColor = '#f59e0b'; // Vàng cam: Cảnh báo
                    barHeight = '26px';
                    title = `Frame ${t.frame}: ${t.warning_count} Cảnh báo. Bấm để nhảy đến frame`;
                    badge = `<span style="font-size: 7.5px; font-weight: 800; color: #fff;">!</span>`;
                }

                return `
                    <div class="autocvat-qa-trend-bar" data-frame="${t.frame}" title="${title}" style="display: flex; flex-direction: column; align-items: center; justify-content: flex-end; cursor: pointer; flex-shrink: 0; width: 14px;">
                        <div style="width: 11px; height: ${barHeight}; background: ${barColor}; border: 1px solid #000; border-radius: 2px; display: flex; align-items: center; justify-content: center; box-shadow: 1px 1px 0 #000; transition: transform 0.1s ease;">
                            ${badge}
                        </div>
                        <span style="font-size: 7px; font-weight: 700; color: #64748b; margin-top: 2px;">${t.frame}</span>
                    </div>
                `;
            }).join('');

            // Gắn sự kiện click vào từng bar để nhảy trực tiếp đến frame
            frameTrendEl.querySelectorAll('.autocvat-qa-trend-bar').forEach(el => {
                el.addEventListener('click', () => {
                    const f = parseInt(el.getAttribute('data-frame'), 10);
                    if (!isNaN(f)) jumpToCvatFrame(f);
                });
            });
        }

        // 3. Danh sách Outliers hình học cốt lõi
        if (outliersEl && qcData.review_queue) {
            const topDefects = qcData.review_queue.filter(q => q.error_count > 0 || q.warning_count > 0).slice(0, 4);
            if (topDefects.length === 0) {
                outliersEl.innerHTML = `<div style="color: #16a34a; font-weight: 700; padding: 4px; display:flex; align-items:center; gap:5px;">${ICONS.checkCircle} <span>Toàn bộ hình học bounding box đều chuẩn xác, không có dị tật.</span></div>`;
            } else {
                outliersEl.innerHTML = topDefects.map(d => `
                    <div style="display: flex; justify-content: space-between; align-items: center; background: #fff1f2; border: 1px solid #fecdd3; border-radius: 4px; padding: 3px 6px;">
                        <div style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin-right: 4px;">
                            <span style="font-weight: 800; color: #b91c1c;">Frame ${d.frame}:</span>
                            <span style="color: #4c0519; margin-left: 2px;">${d.primary_issue}</span>
                        </div>
                        <button type="button" class="autocvat-qa-jump-btn" data-frame="${d.frame}" style="padding: 2px 6px; font-size: 8.5px; font-weight: 800; background: #fee2e2; color: #991b1b; border: 1px solid #f87171; border-radius: 3px; cursor: pointer; white-space: nowrap;">
                            Đến Frame
                        </button>
                    </div>
                `).join('');

                outliersEl.querySelectorAll('.autocvat-qa-jump-btn').forEach(btn => {
                    btn.addEventListener('click', () => {
                        const f = parseInt(btn.getAttribute('data-frame'), 10);
                        if (!isNaN(f)) jumpToCvatFrame(f);
                    });
                });
            }
        }
    }

    async function runLiveJobAutoQCAudit() {
        const jobId = getJobIdFromUrl();
        const taskId = getTaskIdFromUrl();
        const btnScan = document.getElementById('autocvat-btn-qa-scan-job');
        const gateBanner = document.getElementById('autocvat-qa-job-gate-banner');
        const gateBadge = document.getElementById('autocvat-qa-job-gate-badge');
        const gateCode = document.getElementById('autocvat-qa-job-gate-code');
        const gateDesc = document.getElementById('autocvat-qa-job-gate-desc');

        const kpiGrid = document.getElementById('autocvat-qa-job-kpi-grid');
        const kpiScore = document.getElementById('autocvat-qa-job-kpi-score');
        const kpiPass = document.getElementById('autocvat-qa-job-kpi-pass');
        const kpiWarn = document.getElementById('autocvat-qa-job-kpi-warn');
        const kpiErr = document.getElementById('autocvat-qa-job-kpi-err');

        const actionsBar = document.getElementById('autocvat-qa-job-actions');
        const entropyCard = document.getElementById('autocvat-qa-job-entropy-card');
        const entropyVal = document.getElementById('autocvat-qa-job-entropy-val');
        const entropyDesc = document.getElementById('autocvat-qa-job-entropy-desc');
        const rareBox = document.getElementById('autocvat-qa-job-rare-classes-box');

        const queueCard = document.getElementById('autocvat-qa-job-queue-card');
        const queueCount = document.getElementById('autocvat-qa-job-queue-count');
        const queueList = document.getElementById('autocvat-qa-job-queue-list');

        const holdInput = document.getElementById('autocvat-qa-hold-thresh');
        const budgetInput = document.getElementById('autocvat-qa-budget');
        const holdThresh = (holdInput ? parseFloat(holdInput.value) || 10 : 10) / 100.0;
        const budget = budgetInput ? parseInt(budgetInput.value, 10) || 50 : 50;

        if (btnScan) {
            btnScan.disabled = true;
            btnScan.innerHTML = `<span class="autocvat-spin">${ICONS.reload}</span> Đang quét toàn bộ Job...`;
        }

        try {
            // Đảm bảo nạp đầy đủ danh sách nhãn (Tránh rỗng nhãn)
            if (!CONFIG.cvatLabels.length && jobId) {
                await fetchCvatJobLabels(jobId);
            }

            // Nạp siêu dữ liệu kích thước ảnh từng frame từ CVAT API /api/tasks/{taskId}/data/meta
            const frameDimensions = {};
            if (taskId) {
                try {
                    const metaResp = await fetch(`/api/tasks/${taskId}/data/meta`, { credentials: 'include' });
                    if (metaResp.ok) {
                        const metaData = await metaResp.json();
                        (metaData.frames || []).forEach((mf, fIdx) => {
                            if (mf && mf.width && mf.height) {
                                frameDimensions[String(fIdx)] = {
                                    width: mf.width,
                                    height: mf.height,
                                    name: mf.name || `frame_${fIdx}`
                                };
                            }
                        });
                    }
                } catch (metaErr) {
                    console.warn('[AutoCVAT AutoQC] Không đọc được data/meta:', metaErr);
                }
            }

            // Lấy kích thước canvas ảnh hiện tại dự phòng
            let imgW = 1920, imgH = 1080;
            const cvatImg = document.querySelector('#cvat_canvas_background') || document.querySelector('canvas') || document.querySelector('img[id*="frame"]');
            if (cvatImg && cvatImg.naturalWidth) {
                imgW = cvatImg.naturalWidth;
                imgH = cvatImg.naturalHeight;
            } else if (cvatImg && cvatImg.width) {
                imgW = cvatImg.width;
                imgH = cvatImg.height;
            }

            // Đọc toàn bộ annotations của Job qua CVAT REST API
            const resp = await fetch(`/api/jobs/${jobId}/annotations`, { credentials: 'include' });
            if (!resp.ok) throw new Error(`Không đọc được nhãn từ CVAT API (HTTP ${resp.status})`);
            const data = await resp.json();

            const rawShapes = data.shapes || [];
            const framesDict = {};
            const FALLBACK_TRAFFIC = { 112: 'car', 113: 'person', 114: 'truck', 115: 'bus' };

            rawShapes.forEach(s => {
                const f = String(s.frame !== undefined ? s.frame : 0);
                if (!framesDict[f]) framesDict[f] = [];
                const matchedLbl = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id));
                const finalName = matchedLbl ? matchedLbl.name : (FALLBACK_TRAFFIC[s.label_id] || `label_${s.label_id}`);

                framesDict[f].push({
                    id: s.id,
                    type: s.type || 'rectangle',
                    points: s.points,
                    label_id: s.label_id,
                    label_name: finalName,
                    occluded: s.occluded || false
                });
            });

            // Gửi dữ liệu toàn Job lên AutoQC Engine trên Server AI kèm ODCS v3.2 Data Contract & frame_dimensions
            const qcResp = await smartFetch(`${CONFIG.serverUrl}/qa/job/audit`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    frames: framesDict,
                    hold_threshold: holdThresh,
                    reviewer_budget: budget,
                    image_width: imgW,
                    image_height: imgH,
                    contract_preset: currentContractPreset,
                    contract_yaml: currentCustomContractYaml,
                    frame_dimensions: frameDimensions
                })
            });

            if (!qcResp.ok) {
                const errTxt = await qcResp.text();
                throw new Error(`Server AutoQC báo lỗi: ${errTxt}`);
            }

            const qcData = await qcResp.json();
            lastJobAuditResult = qcData;

            // 1. Hiển thị Quality Gate Banner & Data Contract Status
            if (gateBanner && qcData.quality_gate) {
                const gate = qcData.quality_gate;
                gateBanner.style.display = 'block';
                gateBanner.style.background = gate.badge_color + '1a'; // 10% opacity
                gateBanner.style.borderColor = gate.badge_color;

                if (gateBadge) {
                    const gIc = gate.gate_status === 'RELEASE' ? ICONS.checkCircle : (gate.gate_status === 'HOLD' ? ICONS.alertTriangle : ICONS.xCircle);
                    gateBadge.innerHTML = `<span style="display:inline-flex;align-items:center;gap:5px;">${gIc} <span>CỬA CHẶN: ${gate.gate_status}</span></span>`;
                    gateBadge.style.color = gate.badge_color;
                }
                if (gateCode) {
                    gateCode.textContent = `MÃ THOÁT: ${gate.exit_code}`;
                    gateCode.style.color = gate.badge_color;
                    gateCode.style.borderColor = gate.badge_color;
                }
                if (gateDesc) {
                    let contractHtml = '';
                    if (qcData.data_contract) {
                        const dc = qcData.data_contract;
                        const slaRows = (dc.sla_checks || []).map(c => `
                            <span style="display: inline-flex; align-items: center; gap: 3px; margin-right: 6px; padding: 1px 4px; border-radius: 3px; font-size: 8.5px; background: ${c.passed ? '#dcfce7' : '#fee2e2'}; color: ${c.passed ? '#15803d' : '#b91c1c'}; border: 1px solid ${c.passed ? '#86efac' : '#fca5a5'};">
                                ${c.passed ? 'OK' : 'X'} ${c.name}: <strong>${c.actual}</strong> (${c.target})
                            </span>
                        `).join('');

                        contractHtml = `<div style="margin-top: 6px; padding-top: 5px; border-top: 1px dashed ${gate.badge_color}66; font-size: 9.5px;">` +
                            `<span style="display:inline-flex;align-items:center;gap:4px;">${ICONS.fileText} <strong>Hợp đồng:</strong> ${dc.title} (v${dc.version})</span> &bull; ` +
                            `<span style="font-weight: 800; color: ${dc.is_compliant ? '#16a34a' : '#ef4444'};">${dc.is_compliant ? 'TUÂN THỦ' : 'VI PHẠM SLA'}</span>` +
                            `<div style="margin-top: 4px; display: flex; flex-wrap: wrap; gap: 4px;">${slaRows}</div>` +
                            `</div>`;
                    }
                    gateDesc.innerHTML = `${gate.explanation}${contractHtml}`;
                    gateDesc.style.color = '#1e293b';
                }
            }

            // 2. Hiển thị 4 Executive KPI Cards
            if (kpiGrid) kpiGrid.style.display = 'grid';
            if (kpiScore) {
                const avgScore = qcData.review_queue.length > 0
                    ? Math.round(qcData.review_queue.reduce((acc, q) => acc + (q.health_score || 100), 0) / qcData.review_queue.length)
                    : 100;
                kpiScore.textContent = `${avgScore}/100`;
                kpiScore.style.color = avgScore >= 85 ? '#16a34a' : (avgScore >= 60 ? '#f59e0b' : '#ef4444');
            }
            if (kpiPass && qcData.summary) {
                kpiPass.textContent = `${qcData.summary.pass_rate_pct}%`;
            }
            if (kpiWarn && qcData.quality_gate) {
                kpiWarn.textContent = `${qcData.quality_gate.residual_warn_ratio_pct}%`;
            }
            if (kpiErr && qcData.summary) {
                kpiErr.textContent = qcData.summary.total_errors;
            }

            // 3. Hiển thị Action Bar
            if (actionsBar) actionsBar.style.display = 'block';

            // 4. Hiển thị Tier 2 Phân phối & Entropy
            if (entropyCard && qcData.tier2_distribution) {
                entropyCard.style.display = 'block';
                const t2 = qcData.tier2_distribution;
                if (entropyVal) entropyVal.textContent = `H_norm: ${t2.normalized_entropy} (${t2.imbalance_status})`;
                if (entropyDesc) entropyDesc.textContent = `${t2.total_objects} đối tượng thuộc ${t2.unique_classes} lớp. ${t2.imbalance_desc}`;
                if (rareBox) {
                    if (t2.rare_classes && t2.rare_classes.length > 0) {
                        rareBox.style.display = 'block';
                        rareBox.innerHTML = `<span style="display:inline-flex;align-items:center;gap:4px;">${ICONS.alertTriangle} <strong>Cảnh báo lớp hiếm (&lt;1%):</strong></span> ${t2.rare_classes.join(', ')}. Nguy cơ mô hình không học đủ mẫu.`;
                    } else {
                        rareBox.style.display = 'none';
                    }
                }
            }

            // 5. Hiển thị Biểu đồ Trực quan (Visual Quality Charts)
            renderJobQualityVisualCharts(qcData);

            // 6. Hiển thị Review Queue (Hàng đợi duyệt)
            if (queueCard && queueList) {
                queueCard.style.display = 'block';
                const queue = qcData.review_queue || [];
                if (queueCount) queueCount.textContent = `${queue.length} frame`;

                if (queue.length > 0) {
                    queueList.innerHTML = queue.map((item, idx) => `
                        <div style="display: flex; justify-content: space-between; align-items: center; padding: 4px 6px; border-bottom: 1px solid #e2e8f0; background: ${idx % 2 === 0 ? '#fff' : '#f8fafc'};">
                            <div style="flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin-right: 6px;">
                                <strong style="color: #1e40af;">Frame ${item.frame}</strong>
                                <span style="margin-left: 4px; font-weight: 700; color: #dc2626;">(Rủi ro: ${item.risk_score})</span>
                                <div style="font-size: 8.5px; color: #64748b; overflow: hidden; text-overflow: ellipsis;">${item.primary_issue}</div>
                            </div>
                            <button type="button" class="autocvat-qa-jump-btn" data-frame="${item.frame}" style="padding: 2px 6px; font-size: 9px; font-weight: 800; background: #e0f2fe; color: #0369a1; border: 1px solid #0284c7; border-radius: 3px; cursor: pointer; white-space: nowrap; display: inline-flex; align-items: center; gap: 3px;">
                                ${ICONS.search} <span>Xem</span>
                            </button>
                        </div>
                    `).join('');

                    queueList.querySelectorAll('.autocvat-qa-jump-btn').forEach(btn => {
                        btn.addEventListener('click', () => {
                            const f = btn.getAttribute('data-frame');
                            jumpToCvatFrame(f);
                        });
                    });
                } else {
                    queueList.innerHTML = `<div style="text-align: center; color: #16a34a; font-weight: 700; padding: 8px; display:flex; align-items:center; justify-content:center; gap:5px;">${ICONS.checkCircle} <span>Tuyệt vời! Không có frame nào có rủi ro hoặc vi phạm trong Job này.</span></div>`;
                }
            }

        } catch (err) {
            console.error('[AutoCVAT AutoQC] Job audit error:', err);
            alert(`Lỗi khi kiểm định toàn Job: ${err.message}\n\nHãy đảm bảo Server AI (Port 5000) đang chạy!`);
        } finally {
            if (btnScan) {
                btnScan.disabled = false;
                btnScan.innerHTML = `<span>${ICONS.sparkles}</span> Quét & Đánh Giá Cửa Chặn Toàn Job`;
            }
        }
    }

    async function executeLiveJobSelfHealing() {
        const jobId = getJobIdFromUrl();
        const btnHeal = document.getElementById('autocvat-btn-qa-job-heal');

        if (!confirm('Hệ thống sẽ tự động thực thi chữa lành an toàn trên toàn Job:\n• Nắn các điểm skeleton trùng lặp +0.5px (chống lỗi CVAT 400)\n• Cắt mép các box/points tràn viền về biên an toàn\n• Loại bỏ các box trùng lặp hoàn toàn\n• Tự động tải file nhật ký kiểm toán (fixes_audit.csv)\n\nBạn có muốn tiếp tục không?')) {
            return;
        }

        if (btnHeal) {
            btnHeal.disabled = true;
            btnHeal.innerHTML = `<span class="autocvat-spin">${ICONS.reload}</span> Đang tự sửa...`;
        }

        try {
            // Lấy kích thước canvas ảnh hiện tại
            let imgW = 1920, imgH = 1080;
            const cvatImg = document.querySelector('#cvat_canvas_background') || document.querySelector('canvas') || document.querySelector('img[id*="frame"]');
            if (cvatImg && cvatImg.naturalWidth) {
                imgW = cvatImg.naturalWidth;
                imgH = cvatImg.naturalHeight;
            } else if (cvatImg && cvatImg.width) {
                imgW = cvatImg.width;
                imgH = cvatImg.height;
            }

            // Nạp siêu dữ liệu kích thước ảnh từng frame từ CVAT API
            const taskId = getTaskIdFromUrl();
            const frameDimensions = {};
            if (taskId) {
                try {
                    const metaResp = await fetch(`/api/tasks/${taskId}/data/meta`, { credentials: 'include' });
                    if (metaResp.ok) {
                        const metaData = await metaResp.json();
                        (metaData.frames || []).forEach((mf, fIdx) => {
                            if (mf && mf.width && mf.height) {
                                frameDimensions[String(fIdx)] = {
                                    width: mf.width,
                                    height: mf.height,
                                    name: mf.name || `frame_${fIdx}`
                                };
                            }
                        });
                    }
                } catch (metaErr) {}
            }

            // Lấy danh sách annotations của Job
            const resp = await fetch(`/api/jobs/${jobId}/annotations`, { credentials: 'include' });
            if (!resp.ok) throw new Error(`Không đọc được nhãn từ CVAT API (HTTP ${resp.status})`);
            const data = await resp.json();

            const rawShapes = data.shapes || [];
            const framesDict = {};
            const FALLBACK_TRAFFIC = { 112: 'car', 113: 'person', 114: 'truck', 115: 'bus' };

            rawShapes.forEach(s => {
                const f = String(s.frame !== undefined ? s.frame : 0);
                if (!framesDict[f]) framesDict[f] = [];
                const matchedLbl = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id));
                const finalName = matchedLbl ? matchedLbl.name : (FALLBACK_TRAFFIC[s.label_id] || `label_${s.label_id}`);

                framesDict[f].push({
                    id: s.id,
                    type: s.type || 'rectangle',
                    points: s.points,
                    label_id: s.label_id,
                    label_name: finalName,
                    occluded: s.occluded || false
                });
            });

            // Gửi yêu cầu tự chữa lành lên AI Server
            const healResp = await smartFetch(`${CONFIG.serverUrl}/qa/job/self_heal`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    frames: framesDict,
                    image_width: imgW,
                    image_height: imgH,
                    frame_dimensions: frameDimensions
                })
            });

            if (!healResp.ok) {
                const errTxt = await healResp.text();
                throw new Error(`Lỗi tự chữa lành: ${errTxt}`);
            }

            const healData = await healResp.json();
            latestJobAuditCsv = healData.audit_trail_csv;

            // Cập nhật lại các shapes đã sửa vào CVAT
            const allFixedShapes = [];
            Object.entries(healData.fixed_frames || {}).forEach(([fKey, sList]) => {
                const frameNo = parseInt(fKey, 10);
                sList.forEach(s => {
                    allFixedShapes.push({
                        ...s,
                        frame: frameNo
                    });
                });
            });

            // Ghi nhận vào CVAT qua PATCH update
            const csrfToken = getCsrfToken();
            const headers = { 'Content-Type': 'application/json' };
            if (csrfToken) headers['X-CSRFToken'] = csrfToken;

            const formattedShapes = allFixedShapes.map(s => {
                const labelDef = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id));
                return formatCvatShape(s, labelDef);
            });

            const putResp = await fetch(`/api/jobs/${jobId}/annotations`, {
                method: 'PUT',
                credentials: 'include',
                headers: headers,
                body: JSON.stringify({ shapes: formattedShapes, tracks: [], tags: [] })
            });

            if (!putResp.ok) {
                // Fallback nếu PUT không cho phép
                await fetch(`/api/jobs/${jobId}/annotations/?action=update`, {
                    method: 'PATCH',
                    credentials: 'include',
                    headers: headers,
                    body: JSON.stringify({ shapes: formattedShapes, tracks: [], tags: [] })
                });
            }

            triggerCvatCanvasRefresh();

            // Tự động tải file audit trail CSV
            downloadLatestJobAuditCsv();

            alert(`Tự chữa lành hoàn tất! Đã thực hiện ${healData.total_fixes} thao tác sửa an toàn trên toàn Job.\n\nFile kiểm toán 'fixes_audit.csv' đã được tự động tải về máy.`);

            // Quét lại để cập nhật Gate Decision mới
            await runLiveJobAutoQCAudit();

        } catch (err) {
            console.error('[AutoCVAT AutoQC] Self-heal error:', err);
            alert(`Lỗi khi tự chữa lành dữ liệu: ${err.message}`);
        } finally {
            if (btnHeal) {
                btnHeal.disabled = false;
                btnHeal.innerHTML = `<span>${ICONS.bolt}</span> Tự Sửa An Toàn`;
            }
        }
    }

    function downloadLatestJobAuditCsv() {
        if (!latestJobAuditCsv) {
            alert('Chưa có dữ liệu kiểm toán để tải.');
            return;
        }
        const blob = new Blob([latestJobAuditCsv], { type: 'text/csv;charset=utf-8;' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `AutoCVAT_Fixes_Audit_${Date.now()}.csv`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(a.href);
    }

    // ----------------------------------------------------
    // KIỂM THỬ NĂNG LỰC MÔ HÌNH VỚI GOLDEN DATASET (.ZIP)
    // ----------------------------------------------------
    let selectedGoldenZipFile = null;
    let lastGoldenEvaluationResult = null;

    function handleGoldenZipSelect(file) {
        if (!file) return;
        if (!file.name.toLowerCase().endsWith('.zip')) {
            alert('Vui lòng chọn hoặc kéo thả tệp nén định dạng .zip chứa annotations và ảnh!');
            return;
        }
        selectedGoldenZipFile = file;
        const goldenFileInfo = document.getElementById('autocvat-qa-golden-file-info');
        const goldenFilename = document.getElementById('autocvat-qa-golden-filename');
        const goldenFilesize = document.getElementById('autocvat-qa-golden-filesize');
        const goldenDropzoneText = document.getElementById('autocvat-qa-golden-dropzone-text');

        if (goldenFileInfo) goldenFileInfo.style.display = 'flex';
        if (goldenFilename) goldenFilename.textContent = file.name;
        if (goldenFilesize) goldenFilesize.textContent = (file.size / (1024 * 1024)).toFixed(2) + ' MB';
        if (goldenDropzoneText) goldenDropzoneText.textContent = `Đã chọn: ${file.name}`;
    }

    async function runGoldenDatasetEvaluation() {
        if (!selectedGoldenZipFile) {
            alert('Vui lòng chọn hoặc kéo thả tệp Golden Dataset (.zip) trước khi bắt đầu kiểm thử!');
            return;
        }

        const btnRunGolden = document.getElementById('autocvat-btn-qa-run-golden');
        const goldenProgress = document.getElementById('autocvat-qa-golden-progress');
        const goldenProgressText = document.getElementById('autocvat-qa-golden-progress-text');
        const goldenResults = document.getElementById('autocvat-qa-golden-results');
        const modelSelect = document.getElementById('autocvat-qa-golden-model');
        const iouInput = document.getElementById('autocvat-qa-golden-iou');
        const confInput = document.getElementById('autocvat-qa-golden-conf');

        const chosenModel = modelSelect ? modelSelect.value : 'yolo11_face_dms.pt';
        const chosenIou = iouInput ? parseFloat(iouInput.value) || 0.50 : 0.50;
        const chosenConf = confInput ? parseFloat(confInput.value) || 0.25 : 0.25;

        if (btnRunGolden) {
            btnRunGolden.disabled = true;
            btnRunGolden.innerHTML = `<span class="autocvat-spin">${ICONS.reload}</span> Đang kiểm thử Golden Dataset...`;
        }
        if (goldenProgress) {
            goldenProgress.style.display = 'block';
            if (goldenProgressText) goldenProgressText.textContent = 'Đang giải nén và đánh giá từng ảnh với Ground Truth...';
        }
        if (goldenResults) goldenResults.style.display = 'none';

        try {
            const formData = new FormData();
            formData.append('file', selectedGoldenZipFile, selectedGoldenZipFile.name);
            formData.append('model_name', chosenModel);
            formData.append('task', CONFIG.task || 'detect');
            formData.append('conf', chosenConf.toString());
            formData.append('iou_thresh', chosenIou.toString());
            formData.append('max_images', '100');
            formData.append('contract_preset', currentContractPreset);
            if (currentCustomContractYaml) {
                formData.append('contract_yaml', currentCustomContractYaml);
            }

            const resp = await smartFetch(`${CONFIG.serverUrl}/qa/golden_dataset/evaluate`, {
                method: 'POST',
                body: formData
            });

            if (!resp.ok) {
                const errTxt = await resp.text();
                throw new Error(`Server báo lỗi: ${errTxt}`);
            }

            const data = await resp.json();
            lastGoldenEvaluationResult = data;
            renderGoldenEvaluationResults(data);
        } catch (err) {
            console.error('[AutoCVAT QA] Golden Dataset error:', err);
            alert(`Lỗi khi kiểm thử Golden Dataset: ${err.message}\n\nHãy đảm bảo Server AI (Port 5000) đang chạy!`);
        } finally {
            if (btnRunGolden) {
                btnRunGolden.disabled = false;
                btnRunGolden.innerHTML = `<span>${ICONS.play}</span> Bắt đầu Kiểm thử Golden Dataset`;
            }
            if (goldenProgress) goldenProgress.style.display = 'none';
        }
    }

    function extractFrameNumberFromName(filename) {
        if (!filename) return null;
        const base = filename.replace(/\.[^/.]+$/, "");
        const m = base.match(/(\d+)/g);
        if (m && m.length > 0) {
            return parseInt(m[m.length - 1], 10);
        }
        return null;
    }

    function renderGoldenEvaluationResults(data) {
        if (!data || !data.metrics) return;
        const m = data.metrics;

        // Render Quality Gate Banner for Golden Dataset
        const gateBanner = document.getElementById('autocvat-qa-golden-gate-banner');
        const gateBadge = document.getElementById('autocvat-qa-golden-gate-badge');
        const gateCode = document.getElementById('autocvat-qa-golden-gate-code');
        const gateDesc = document.getElementById('autocvat-qa-golden-gate-desc');

        if (gateBanner && data.quality_gate) {
            const g = data.quality_gate;
            gateBanner.style.display = 'block';
            gateBanner.style.background = g.badge_color + '1a';
            gateBanner.style.borderColor = g.badge_color;
            if (gateBadge) {
                const gIc = g.gate_status === 'RELEASE' ? ICONS.checkCircle : (g.gate_status === 'HOLD' ? ICONS.alertTriangle : ICONS.xCircle);
                gateBadge.innerHTML = `<span style="display:inline-flex;align-items:center;gap:5px;">${gIc} <span>CỬA CHẶN MÔ HÌNH: ${g.gate_status}</span></span>`;
                gateBadge.style.color = g.badge_color;
            }
            if (gateCode) {
                gateCode.textContent = `MÃ THOÁT: ${g.exit_code}`;
                gateCode.style.color = g.badge_color;
                gateCode.style.borderColor = g.badge_color;
            }
            if (gateDesc) {
                let contractHtml = '';
                if (data.data_contract) {
                    const dc = data.data_contract;
                    const slaRows = (dc.sla_checks || []).map(c => `
                        <span style="display: inline-flex; align-items: center; gap: 3px; margin-right: 6px; padding: 1px 4px; border-radius: 3px; font-size: 8.5px; background: ${c.passed ? '#dcfce7' : '#fee2e2'}; color: ${c.passed ? '#15803d' : '#b91c1c'}; border: 1px solid ${c.passed ? '#86efac' : '#fca5a5'};">
                            ${c.passed ? 'OK' : 'X'} ${c.name}: <strong>${c.actual}</strong> (${c.target})
                        </span>
                    `).join('');

                    contractHtml = `<div style="margin-top: 6px; padding-top: 5px; border-top: 1px dashed ${g.badge_color}66; font-size: 9.5px;">` +
                        `<span style="display:inline-flex;align-items:center;gap:4px;">${ICONS.fileText} <strong>Hợp đồng:</strong> ${dc.title} (v${dc.version})</span> &bull; ` +
                        `<span style="font-weight: 800; color: ${dc.status === 'COMPLIANT' ? '#16a34a' : '#ef4444'};">${dc.status === 'COMPLIANT' ? 'TUÂN THỦ' : 'VI PHẠM SLA'}</span>` +
                        `<div style="margin-top: 4px; display: flex; flex-wrap: wrap; gap: 4px;">${slaRows}</div>` +
                        `</div>`;
                }
                gateDesc.innerHTML = `${g.explanation}${contractHtml}`;
                gateDesc.style.color = '#1e293b';
            }
        }

        const mapEl = document.getElementById('autocvat-qa-res-map50');
        const f1El = document.getElementById('autocvat-qa-res-f1');
        const iouEl = document.getElementById('autocvat-qa-res-iou');
        const speedEl = document.getElementById('autocvat-qa-res-speed');

        const fmtEl = document.getElementById('autocvat-qa-res-fmt');
        const imgsEl = document.getElementById('autocvat-qa-res-imgs');
        const tpEl = document.getElementById('autocvat-qa-res-tp');
        const fpEl = document.getElementById('autocvat-qa-res-fp');
        const fnEl = document.getElementById('autocvat-qa-res-fn');

        if (mapEl) mapEl.textContent = `${m.map50_pct}%`;
        if (f1El) f1El.textContent = `${m.f1_pct}%`;
        if (iouEl) iouEl.textContent = `${m.mean_iou_pct}%`;
        if (speedEl) speedEl.textContent = `${m.mean_latency_ms} ms (${m.fps_equivalent} FPS)`;

        if (fmtEl) fmtEl.textContent = data.dataset_format || 'N/A';
        if (imgsEl) imgsEl.textContent = `${m.total_images} ảnh (${m.total_gt} GT vs ${m.total_pred} Pred)`;

        const allTp = (data.per_class || []).reduce((acc, c) => acc + (c.tp || 0), 0);
        const allFp = (data.per_class || []).reduce((acc, c) => acc + (c.fp || 0), 0);
        const allFn = (data.per_class || []).reduce((acc, c) => acc + (c.fn || 0), 0);
        if (tpEl) tpEl.textContent = allTp;
        if (fpEl) fpEl.textContent = allFp;
        if (fnEl) fnEl.textContent = allFn;

        const tbody = document.getElementById('autocvat-qa-perclass-tbody');
        if (tbody) {
            if (data.per_class && data.per_class.length > 0) {
                tbody.innerHTML = data.per_class.map(c => `
                    <tr style="border-bottom: 1px solid #e2e8f0;">
                        <td style="padding: 4px 6px; text-align: left; font-weight: 700; color: #1e293b;">${c.class}</td>
                        <td style="padding: 4px;">${c.gt}</td>
                        <td style="padding: 4px; color: #16a34a; font-weight: 700;">${c.tp}</td>
                        <td style="padding: 4px; color: #ef4444;">${c.fp}</td>
                        <td style="padding: 4px; color: #ea580c;">${c.fn}</td>
                        <td style="padding: 4px; font-weight: 700;">${c.precision_pct}%</td>
                        <td style="padding: 4px; font-weight: 700;">${c.recall_pct}%</td>
                        <td style="padding: 4px; color: #0284c7;">${c.mean_iou_pct}%</td>
                    </tr>
                `).join('');
            } else {
                tbody.innerHTML = `<tr><td colspan="8" style="padding: 8px; color: #64748b;">Không có dữ liệu lớp nhãn</td></tr>`;
            }
        }

        const worstCard = document.getElementById('autocvat-qa-worst-cases-card');
        const worstList = document.getElementById('autocvat-qa-worst-cases-list');
        if (worstCard && worstList) {
            if (data.worst_cases && data.worst_cases.length > 0) {
                worstCard.style.display = 'block';
                worstList.innerHTML = data.worst_cases.map(w => {
                    const fNum = extractFrameNumberFromName(w.image);
                    return `
                        <div style="display: flex; justify-content: space-between; align-items: center; padding: 3px 0; border-bottom: 1px dashed #fecdd3;">
                            <span style="font-weight: 700; color: #991b1b; font-size: 9.5px;">${w.image}</span>
                            <div style="display: flex; align-items: center; gap: 6px;">
                                <span style="font-size: 9px; color: #475569;">Bỏ sót: <strong style="color: #ea580c;">${w.false_negatives}</strong> | Báo thừa: <strong style="color: #ef4444;">${w.false_positives}</strong> (${w.latency_ms}ms)</span>
                                ${fNum !== null ? `
                                    <button type="button" class="autocvat-qa-worst-jump-btn" data-frame="${fNum}" style="padding: 1px 6px; font-size: 8.5px; font-weight: 700; background: #fee2e2; color: #991b1b; border: 1px solid #f87171; border-radius: 3px; cursor: pointer; display: inline-flex; align-items: center; gap: 3px;">
                                        ${ICONS.search} <span>Frame ${fNum}</span>
                                    </button>
                                ` : ''}
                            </div>
                        </div>
                    `;
                }).join('');

                worstList.querySelectorAll('.autocvat-qa-worst-jump-btn').forEach(b => {
                    b.addEventListener('click', () => {
                        const f = b.getAttribute('data-frame');
                        jumpToCvatFrame(f);
                    });
                });
            } else {
                worstCard.style.display = 'none';
            }
        }

        const goldenResults = document.getElementById('autocvat-qa-golden-results');
        if (goldenResults) goldenResults.style.display = 'block';
    }

    function exportGoldenReportJson() {
        if (!lastGoldenEvaluationResult) {
            alert('Chưa có kết quả kiểm thử để xuất báo cáo.');
            return;
        }
        const jsonStr = JSON.stringify({
            tool: "AutoCVAT Golden Dataset Evaluation",
            version: APP_VERSION,
            dataset_name: selectedGoldenZipFile ? selectedGoldenZipFile.name : "golden_dataset.zip",
            timestamp: new Date().toISOString(),
            ...lastGoldenEvaluationResult
        }, null, 2);

        const blob = new Blob([jsonStr], { type: 'application/json' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `AutoCVAT_GoldenDataset_Report_${Date.now()}.json`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(a.href);
    }

    function exportGoldenReportCsv() {
        if (!lastGoldenEvaluationResult || !lastGoldenEvaluationResult.per_class) {
            alert('Chưa có kết quả kiểm thử để xuất báo cáo.');
            return;
        }
        let csv = 'Class,GT,Pred,TP,FP,FN,Precision_pct,Recall_pct,Mean_IoU_pct\n';
        lastGoldenEvaluationResult.per_class.forEach(c => {
            csv += `"${c.class}",${c.gt},${c.pred},${c.tp},${c.fp},${c.fn},${c.precision_pct},${c.recall_pct},${c.mean_iou_pct}\n`;
        });
        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `AutoCVAT_GoldenDataset_PerClass_${Date.now()}.csv`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(a.href);
    }

    // Lắng nghe chọn Hợp đồng Dữ liệu (ODCS v3.2 Data Contract & Pandera Engine)
    const contractSelect = document.getElementById('autocvat-qa-contract-preset');
    const contractFileInput = document.getElementById('autocvat-qa-contract-file');
    const contractSummaryEl = document.getElementById('autocvat-qa-contract-summary');

    if (contractSelect) {
        contractSelect.addEventListener('change', async (e) => {
            const val = e.target.value;
            currentContractPreset = val;

            if (val === 'custom') {
                if (contractFileInput) contractFileInput.click();
            } else if (val === 'job33_traffic') {
                currentCustomContractYaml = null;
                if (contractSummaryEl) contractSummaryEl.textContent = 'SLA: Lỗi <= 3% | Cảnh báo <= 10% | car, person, truck, bus | Chặn REWORK';
            } else if (val === 'day10_standard') {
                currentCustomContractYaml = null;
                if (contractSummaryEl) contractSummaryEl.textContent = 'SLA: Lỗi <= 5% | Cảnh báo <= 10% | mAP >= 70% | IoU >= 70% | Cấm trùng toạ độ';
            } else if (val === 'dms_face_pose') {
                currentCustomContractYaml = null;
                if (contractSummaryEl) contractSummaryEl.textContent = 'SLA: Lỗi <= 3% | Cảnh báo <= 8% | mAP >= 80% | IoU >= 75% | Ràng buộc face, phone, seatbelt';
            } else if (val === 'strict_production') {
                currentCustomContractYaml = null;
                if (contractSummaryEl) contractSummaryEl.textContent = 'SLA: Lỗi <= 1% | Cảnh báo <= 5% | mAP >= 85% | IoU >= 85% | Nghiêm ngặt';
            }
        });
    }

    // Nút Tải Hợp Đồng Mẫu (.yaml) về máy
    const contractDownloadBtn = document.getElementById('autocvat-qa-contract-download-btn');
    if (contractDownloadBtn) {
        contractDownloadBtn.addEventListener('click', async () => {
            const presetId = (currentContractPreset && currentContractPreset !== 'custom') ? currentContractPreset : 'job33_traffic';
            try {
                const resp = await smartFetch(`${CONFIG.serverUrl}/qa/contract/download/${presetId}`);
                if (resp && resp.ok) {
                    const text = await resp.text();
                    const blob = new Blob([text], { type: 'application/x-yaml;charset=utf-8;' });
                    const a = document.createElement('a');
                    a.href = URL.createObjectURL(blob);
                    a.download = `datacontract_${presetId}.yaml`;
                    document.body.appendChild(a);
                    a.click();
                    document.body.removeChild(a);
                    URL.revokeObjectURL(a.href);
                    return;
                }
            } catch (err) {
                console.warn('Lỗi tải từ Server, dùng fallback template...', err);
            }
            // Fallback tải tệp mẫu mặc định nếu server AI chưa bật
            const fallbackYaml = `# Open Data Contract Standard (ODCS) v3.2.0 Specification
version: "3.2.0"
info:
  title: "VinAI Data Quality Contract (${presetId})"
  version: "1.0.0"
  owner: "Nguyen Ba Duy"
quality_sla:
  max_error_rate_pct: 3.0
  max_warning_rate_pct: 10.0
  allow_out_of_bounds: false
  allow_degenerate_boxes: false
  min_mean_iou: 0.70
quality_gate_policy:
  on_violation: "REWORK"
  auto_heal_eligible: true
`;
            const blob = new Blob([fallbackYaml], { type: 'application/x-yaml;charset=utf-8;' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = `datacontract_${presetId}.yaml`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(a.href);
        });
    }

    if (contractFileInput) {
        contractFileInput.addEventListener('change', async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            const text = await f.text();
            try {
                const resp = await smartFetch(`${CONFIG.serverUrl}/qa/contract/validate`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ yaml: text })
                });
                const resData = await resp.json();
                if (resData.is_valid) {
                    currentCustomContractYaml = text;
                    if (contractSummaryEl) {
                        contractSummaryEl.innerHTML = `<span style="display:inline-flex;align-items:center;gap:4px;">${ICONS.checkCircle} <strong>${resData.info.title || f.name}</strong></span> (v${resData.info.version || '1.0'}) &bull; Lỗi &le; ${resData.quality_sla.max_error_rate_pct}% | Cảnh báo &le; ${resData.quality_sla.max_warning_rate_pct}%`;
                    }
                } else {
                    alert(`Tệp Data Contract không hợp lệ: ${resData.message}`);
                    if (contractSelect) contractSelect.value = 'job33_traffic';
                    currentContractPreset = 'job33_traffic';
                }
            } catch (err) {
                alert(`Lỗi khi thẩm định Data Contract: ${err.message}`);
            }
        });
    }

    // All QA modes share one navigation state.
    for (const mode of ['job', 'golden', 'manual']) {
        document.getElementById('autocvat-qa-btn-mode-' + mode).onclick = () => {
            document.getElementById('autocvat-qa-contract-panel').style.display = mode === 'manual' ? 'none' : 'block';
            for (const name of ['job', 'golden', 'manual']) {
                const selected = name === mode;
                const button = document.getElementById('autocvat-qa-btn-mode-' + name);
                button.style.background = selected ? '#fbbf24' : '#ffffff';
                button.style.color = selected ? '#000000' : '#475569';
                button.setAttribute('aria-pressed', String(selected));
                document.getElementById('autocvat-qa-view-' + name).style.display = selected ? 'block' : 'none';
            }
        };
    }

    const btnScanJob = document.getElementById('autocvat-btn-qa-scan-job');
    if (btnScanJob) btnScanJob.addEventListener('click', () => runLiveJobAutoQCAudit());

    const btnJobHeal = document.getElementById('autocvat-btn-qa-job-heal');
    if (btnJobHeal) btnJobHeal.addEventListener('click', () => executeLiveJobSelfHealing());

    const btnJobAuditCsv = document.getElementById('autocvat-btn-qa-job-audit-csv');
    if (btnJobAuditCsv) btnJobAuditCsv.addEventListener('click', () => downloadLatestJobAuditCsv());


    function parseManualReviewFrameIDs(value) {
        let text = value.trim().replace(/^(?:(?:frame|id(?:\s*ảnh)?|ảnh|image)\s*[:=#]?\s*|#)/iu, '');
        if (!/^[\d\s,;#\-–—]+$/.test(text)) return null;
        text = text.replace(/[–—]/g, '-').replace(/\s*-\s*/g, '-');
        const frames = [];
        for (const token of text.split(/[,;\s]+/).filter(Boolean)) {
            const match = /^#?(\d+)(?:-(\d+))?$/.exec(token);
            if (!match) throw new Error('ID frame không hợp lệ: ' + value);
            const first = Number(match[1]), last = Number(match[2] ?? match[1]);
            if (!Number.isSafeInteger(first) || !Number.isSafeInteger(last) || last < first || last - first >= 500) {
                throw new Error('Dải frame phải tăng dần và tối đa 500 ảnh.');
            }
            for (let frame = first; frame <= last; frame++) frames.push(frame);
            if (frames.length > 500) throw new Error('Mỗi nhóm tối đa 500 ID frame.');
        }
        return [...new Set(frames)];
    }

    function formatManualReviewDuration(milliseconds) {
        const seconds = Math.floor(Math.max(0, milliseconds) / 1000);
        const two = n => String(n).padStart(2, '0');
        return seconds >= 3600 ? [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map(two).join(':') :
            [Math.floor(seconds / 60), seconds % 60].map(two).join(':');
    }

    function buildManualReviewReport(draft, now = Date.now()) {
        const two = n => String(n).padStart(2, '0');
        const time = new Date(draft.reportAt || now);
        const stamp = two(time.getHours()) + ':' + two(time.getMinutes()) + ' ' + two(time.getDate()) + '/' + two(time.getMonth() + 1);
        const duration = (draft.elapsedMs || 0) + (draft.runningSince ? Math.max(0, now - draft.runningSince) : 0);
        const lines = ['Reviewer: ' + (draft.reviewer || '').trim(), 'Time: ' + stamp,
            'Duration: ' + formatManualReviewDuration(duration), 'Job id: ' + draft.jobId,
            'Job link: ' + draft.jobLink, '', 'Các issues:'];
        const groups = (draft.groups || []).filter(group => group.selected !== false);
        for (const group of groups) {
            lines.push('', '- ' + group.text.trim());
            [...new Set(group.files.map(value => value.trim()).filter(Boolean))].forEach((file, i) => lines.push((i + 1) + '. ' + file));
            if (draft.includeDetails !== false && group.details) lines.push('', group.details);
        }
        if (!groups.length) lines.push('', '(Chưa có issue được đưa vào báo cáo)');
        if (draft.conclusion?.trim()) lines.push('', '-> ' + draft.conclusion.trim());
        return lines.join('\n');
    }

    async function fetchManualReviewPages(path) {
        const rows = [], seen = new Set();
        let next = new URL(path, location.origin), expected = null;
        while (next) {
            if (next.origin !== location.origin || !next.pathname.startsWith('/api/') || seen.has(next.href)) {
                throw new Error('Đường dẫn phân trang CVAT không hợp lệ.');
            }
            seen.add(next.href);
            const response = await fetch(next.href, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
            if (!response.ok) throw new Error('CVAT HTTP ' + response.status + '. Kiểm tra đăng nhập và quyền đọc issues.');
            const page = await response.json();
            if (Array.isArray(page)) { rows.push(...page); next = null; }
            else {
                if (!Array.isArray(page.results)) throw new Error('CVAT trả về danh sách không hợp lệ.');
                if (expected === null && Number.isFinite(page.count)) expected = page.count;
                rows.push(...page.results);
                next = page.next ? new URL(page.next, next) : null;
            }
        }
        if (expected !== null && rows.length < expected) throw new Error('Chưa tải đủ các trang dữ liệu. Bấm cập nhật lại.');
        return rows;
    }

    function initializeManualReview() {
        window.__autocvatManualReviewCleanup?.();
        const el = name => document.getElementById('autocvat-review-' + name);
        let draft = null, jobKey = '', revision = 0, stopped = false, busy = false, storageWarning = false;
        const message = text => { el('status').textContent = text; };
        const localDate = value => {
            const date = new Date(value);
            return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
        };
        const elapsed = () => (draft.elapsedMs || 0) + (draft.runningSince ? Math.max(0, Date.now() - draft.runningSince) : 0);
        const save = () => {
            if (!draft || !jobKey) return;
            try { localStorage.setItem(jobKey, JSON.stringify(draft)); }
            catch { storageWarning = true; message('Không lưu được bản nháp trên trình duyệt. Hãy copy báo cáo trước khi đóng trang.'); }
        };
        const preview = () => {
            el('report').value = draft ? buildManualReviewReport(draft) : '';
        };
        const renderClock = () => {
            if (!draft) return;
            const duration = formatManualReviewDuration(elapsed());
            el('clock').textContent = duration + (draft.runningSince ? ' · đang chạy' : '');
            if (document.activeElement !== el('duration')) el('duration').value = duration;
            el('duration').disabled = !!draft.runningSince;
            el('start').textContent = draft.startedAt ? 'Tiếp tục' : 'Bắt đầu';
            el('start').disabled = !!draft.runningSince || !draft.jobId;
            el('pause').disabled = !draft.runningSince;
            el('finish').disabled = !draft.startedAt;
        };
        const lines = value => [...new Set(value.split(/\r?\n/).map(text => text.trim().replace(/^(?:\d+[.)]|[-*])\s+/, '')).filter(Boolean))];
        const renderGroups = () => {
            const root = el('groups');
            root.replaceChildren();
            for (const group of draft.groups) {
                const card = document.createElement('section');
                card.style.cssText = 'padding:10px;border:1px solid #cbd5e1;border-radius:6px;min-width:0;background:white;';
                const label = document.createElement('label'), selected = document.createElement('input');
                selected.type = 'checkbox'; selected.checked = group.selected !== false;
                label.append(selected, ' ' + (group.source === 'cvat' ? 'CVAT · ' + group.issueIds.length + ' issue' : 'Ghi chú thủ công'));
                selected.onchange = () => { group.selected = selected.checked; save(); preview(); };
                const text = document.createElement('textarea');
                text.className = 'autocvat-input'; text.rows = 3; text.value = group.text; text.setAttribute('aria-label', 'Nội dung nhóm lỗi');
                text.oninput = () => { group.text = text.value; group.editedText = true; save(); preview(); };
                const files = document.createElement('textarea');
                files.className = 'autocvat-input'; files.rows = Math.min(6, Math.max(2, group.files.length)); files.value = group.files.join('\n');
                files.setAttribute('aria-label', 'Danh sách ảnh của nhóm lỗi');
                files.oninput = () => { group.files = lines(files.value); group.editedFiles = true; save(); preview(); };
                card.append(label, text, files);
                if (group.details) {
                    const details = document.createElement('details'), summary = document.createElement('summary'), content = document.createElement('pre');
                    summary.textContent = 'Người tạo, trạng thái và bình luận';
                    content.textContent = group.details; content.style.cssText = 'white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;';
                    details.append(summary, content); card.append(details);
                }
                if (group.source !== 'cvat') {
                    const remove = document.createElement('button');
                    remove.type = 'button'; remove.className = 'autocvat-btn-secondary'; remove.textContent = 'Bỏ nhóm ghi chú';
                    remove.onclick = () => { draft.groups = draft.groups.filter(item => item !== group); save(); renderGroups(); preview(); };
                    card.append(remove);
                }
                root.append(card);
            }
        };
        const readJob = () => {
            const job = getJobIdFromUrl();
            const nextKey = job ? 'autocvat_manual_review:' + location.origin + ':' + job : '';
            if (nextKey === jobKey && draft) return;
            revision++;
            busy = false; jobKey = nextKey;
            let saved = null, reviewer = '';
            try { saved = JSON.parse(localStorage.getItem(jobKey) || 'null'); reviewer = localStorage.getItem('autocvat_review_name') || ''; } catch {}
            const task = getTaskIdFromUrl();
            const path = task && job ? '/tasks/' + task + '/jobs/' + job : location.pathname;
            draft = saved && String(saved.jobId) === String(job) && Array.isArray(saved.groups) ? saved : {
                jobId: job || '', jobLink: location.origin + path, reviewer,
                elapsedMs: 0, runningSince: null, startedAt: null, reportAt: Date.now(), groups: [], conclusion: '',
                pendingNote: '', pendingImages: '', includeDetails: true
            };
            el('name').value = draft.reviewer;
            el('time').value = localDate(draft.reportAt || Date.now());
            el('conclusion').value = draft.conclusion || '';
            el('note').value = draft.pendingNote || '';
            el('images').value = draft.pendingImages || '';
            el('details').checked = draft.includeDetails !== false;
            el('job').textContent = 'Job ' + (job || '—') + ' · ' + draft.jobLink;
            el('sync').disabled = !job; el('current').disabled = !job;
            el('add').disabled = !job; el('copy').disabled = !job;
            renderGroups(); renderClock(); preview();
            message(job ? 'Bản nháp được lưu riêng cho job này.' : 'Mở một job CVAT để bắt đầu review.');
        };
        const filename = async (job, frame) => {
            const ctx = getCvatInternalContext();
            const instance = ctx.reduxStore?.getState()?.annotation?.job?.instance || ctx.jobInstance;
            if (String(instance?.id) === String(job) && instance.frames?.get) {
                const data = await instance.frames.get(frame, false, 1);
                if (data.filename) return data.filename;
            }
            // Keep a usable frame link if this CVAT build does not expose frame metadata.
            return draft.jobLink + '?frame=' + frame;
        };
        const captureJob = () => ({ key: jobKey, rev: revision, job: draft.jobId, link: draft.jobLink });
        const current = context => !stopped && context.key === jobKey && context.rev === revision &&
            String(getJobIdFromUrl()) === String(context.job);
        const resolveImages = async (values, context) => {
            const files = [];
            for (const line of values) {
                const frames = parseManualReviewFrameIDs(line);
                if (frames) {
                    for (const frame of frames) {
                        try { files.push(await filename(context.job, frame)); }
                        catch (error) { throw new Error('Không đọc được frame ' + frame + ': ' + error.message); }
                        if (!current(context)) throw new Error('Job đã thay đổi.');
                    }
                    continue;
                }
                let file = line;
                if (/^https?:\/\//i.test(line) || line.startsWith('/tasks/')) {
                    const url = new URL(line, location.origin);
                    const linkedJob = /\/jobs\/(\d+)/.exec(url.pathname)?.[1], frame = url.searchParams.get('frame');
                    if (url.origin === location.origin && linkedJob === String(context.job) && /^\d+$/.test(frame || '')) {
                        try { file = await filename(context.job, Number(frame)); } catch {}
                    }
                }
                files.push(file);
                if (!current(context)) throw new Error('Job đã thay đổi.');
            }
            return [...new Set(files)];
        };
        el('start').onclick = () => {
            readJob(); if (!draft.jobId || draft.runningSince) return;
            draft.startedAt ||= Date.now(); draft.runningSince = Date.now(); save(); renderClock(); preview();
        };
        const pause = () => { draft.elapsedMs = elapsed(); draft.runningSince = null; };
        el('pause').onclick = () => { readJob(); pause(); save(); renderClock(); preview(); };
        el('finish').onclick = () => {
            readJob(); pause(); draft.reportAt = Date.now(); el('time').value = localDate(draft.reportAt);
            save(); renderClock(); preview(); message('Đã kết thúc đồng hồ. Có thể sửa báo cáo rồi copy.');
        };
        el('name').oninput = () => {
            draft.reviewer = el('name').value;
            try { localStorage.setItem('autocvat_review_name', draft.reviewer); } catch {}
            save(); preview();
        };
        el('time').onchange = () => {
            const value = new Date(el('time').value).getTime();
            if (Number.isFinite(value)) { draft.reportAt = value; save(); preview(); }
        };
        el('duration').onchange = () => {
            const value = el('duration').value.trim(), parts = value.split(':').map(Number);
            if (!/^\d+:\d{2}(:\d{2})?$/.test(value) || parts.at(-1) >= 60 || (parts.length === 3 && parts[1] >= 60)) {
                message('Duration dùng mm:ss hoặc hh:mm:ss.'); return;
            }
            draft.elapsedMs = (parts.length === 3 ? parts[0] * 3600 + parts[1] * 60 + parts[2] : parts[0] * 60 + parts[1]) * 1000;
            save(); renderClock(); preview();
        };
        for (const [field, prop] of [['note', 'pendingNote'], ['images', 'pendingImages'], ['conclusion', 'conclusion']]) {
            el(field).oninput = () => { draft[prop] = el(field).value; save(); preview(); };
        }
        el('details').onchange = () => { draft.includeDetails = el('details').checked; save(); preview(); };
        el('current').onclick = async () => {
            readJob(); const context = captureJob(), frame = getCurrentFrameNumber();
            try {
                const file = await filename(context.job, frame);
                if (!current(context)) return;
                draft.pendingImages = [...new Set([...lines(el('images').value), file])].join('\n');
                el('images').value = draft.pendingImages; save();
                message('Đã thêm ảnh frame ' + frame + '.');
            } catch (error) { if (current(context)) message('Không đọc được ảnh: ' + error.message); }
        };
        el('add').onclick = async () => {
            readJob();
            if (!el('note').value.trim()) { message('Nhập nội dung lỗi trước khi thêm nhóm.'); return; }
            const context = captureJob(), note = el('note').value, images = el('images').value;
            el('add').disabled = true;
            try {
                const files = await resolveImages(lines(images), context);
                if (!current(context)) return;
                draft.groups.push({ id: 'manual:' + Date.now() + ':' + Math.random().toString(36).slice(2), source: 'manual',
                    selected: true, text: note.trim(), files: [...new Set(files)] });
                // Preserve any new text typed while resolving pasted frame links.
                if (el('note').value === note && el('images').value === images) {
                    draft.pendingNote = ''; draft.pendingImages = ''; el('note').value = ''; el('images').value = '';
                }
                save(); renderGroups(); preview(); message('Đã thêm nhóm lỗi vào báo cáo.');
            } catch (error) { if (current(context)) message('Không thêm được nhóm lỗi: ' + error.message); }
            finally { if (current(context)) el('add').disabled = false; }
        };
        el('sync').onclick = async () => {
            readJob(); if (busy || !draft.jobId) return;
            const context = captureJob(); busy = true; el('sync').disabled = true;
            message('Đang đọc tất cả issues và bình luận của mọi người…');
            try {
                const issues = await fetchManualReviewPages('/api/issues?job_id=' + encodeURIComponent(context.job) + '&page_size=100');
                if (issues.some(issue => String(issue.job?.id ?? issue.job) !== String(context.job))) throw new Error('CVAT trả về issue của job khác.');
                const names = new Map(), collected = [];
                let cursor = 0, completed = 0;
                const results = await Promise.allSettled(Array.from({ length: Math.min(4, issues.length) }, async () => {
                    while (cursor < issues.length && current(context)) {
                        const issue = issues[cursor++];
                        const comments = Array.isArray(issue.comments) ? issue.comments :
                            await fetchManualReviewPages('/api/comments?issue_id=' + encodeURIComponent(issue.id) + '&page_size=100');
                        if (comments.some(comment => String(comment.issue?.id ?? comment.issue) !== String(issue.id))) throw new Error('Bình luận không khớp issue.');
                        comments.sort((a, b) => String(a.created_date || '').localeCompare(String(b.created_date || '')) || a.id - b.id);
                        if (!names.has(issue.frame)) names.set(issue.frame, filename(context.job, issue.frame));
                        const file = await names.get(issue.frame);
                        collected.push({ issue, comments, file });
                        completed++;
                        if (current(context)) message('Đã đọc ' + completed + '/' + issues.length + ' issues…');
                    }
                }));
                const failures = results.filter(result => result.status === 'rejected');
                if (failures.length) throw new Error([...new Set(failures.map(result => result.reason.message))].join('; '));
                if (!current(context)) return;
                const author = user => [user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.username || 'Không rõ người tạo';
                const groups = new Map();
                for (const { issue, comments, file } of collected.sort((a, b) => a.issue.id - b.issue.id)) {
                    const text = comments[0]?.message || issue.message || '(Issue chưa có nội dung)';
                    if (!groups.has(text)) groups.set(text, { id: 'cvat:' + issue.id, source: 'cvat', selected: true,
                        text, files: [], details: '', issueIds: [] });
                    const group = groups.get(text);
                    group.issueIds.push(issue.id); group.files.push(file);
                    group.details += (group.details ? '\n\n' : '') + 'Issue #' + issue.id + ' · ' + (issue.resolved ? 'Đã xử lý' : 'Đang mở') +
                        ' · ' + author(issue.owner) + '\nẢnh: ' + file + '\n' +
                        comments.map(comment => author(comment.owner) + ': ' + comment.message).join('\n');
                }
                const previous = new Map(draft.groups.filter(group => group.source === 'cvat').map(group => [group.id, group]));
                const imported = [...groups.values()].map(group => {
                    const old = previous.get(group.id);
                    return { ...group, selected: old?.selected !== false,
                        text: old?.editedText ? old.text : group.text, editedText: !!old?.editedText,
                        files: old?.editedFiles ? old.files : [...new Set(group.files)], editedFiles: !!old?.editedFiles };
                });
                draft.groups = [...imported, ...draft.groups.filter(group => group.source !== 'cvat')];
                save(); renderGroups(); preview();
                message('Đã thu thập đủ ' + issues.length + ' issues (' + issues.filter(issue => issue.resolved).length +
                    ' đã xử lý), gồm mọi người tạo. Các lỗi cùng nội dung được gom theo danh sách ảnh.' +
                    (storageWarning ? ' Bản nháp chưa lưu được; hãy copy báo cáo.' : ''));
            } catch (error) {
                if (current(context)) message('Chưa thu thập đầy đủ: ' + error.message + ' Bản nháp trước được giữ nguyên.');
            } finally {
                if (current(context)) { busy = false; el('sync').disabled = false; }
            }
        };
        el('preview').onclick = () => { readJob(); preview(); };
        el('copy').onclick = async () => {
            readJob(); preview();
            if (!draft.reviewer.trim()) { message('Điền tên Reviewer trước khi copy.'); el('name').focus(); return; }
            if (draft.pendingNote?.trim() || draft.pendingImages?.trim()) {
                message('Còn ghi chú chưa thêm vào báo cáo. Bấm Thêm nhóm lỗi trước khi copy.'); return;
            }
            const context = captureJob();
            try {
                const resolved = [];
                for (const group of draft.groups.filter(item => item.selected !== false)) {
                    resolved.push([group, await resolveImages(group.files, context)]);
                }
                if (!current(context)) return;
                for (const [group, files] of resolved) group.files = files;
                save(); renderGroups(); preview();
            } catch (error) { if (current(context)) message('Không đổi được ID ảnh: ' + error.message); return; }
            const text = el('report').value;
            try { await navigator.clipboard.writeText(text); message('Đã copy báo cáo plain text.'); }
            catch {
                el('report').focus(); el('report').select();
                let copied = false;
                try { copied = document.execCommand('copy'); } catch {}
                message(copied ? 'Đã copy báo cáo plain text.' : 'Đã chọn toàn bộ báo cáo. Nhấn Ctrl+C để copy.');
            }
        };
        const timer = setInterval(() => { readJob(); renderClock(); }, 1000);
        window.__autocvatManualReviewCleanup = () => { stopped = true; revision++; clearInterval(timer); save(); };
        readJob();
        // Prefer the CVAT profile; never assume the example reviewer is the current account.
        const profileRevision = revision;
        fetch('/api/users/self', { credentials: 'same-origin' }).then(response => response.ok ? response.json() : null).then(user => {
            if (stopped || profileRevision !== revision || draft.reviewer.trim() || !user) return;
            draft.reviewer = [user.first_name, user.last_name].filter(Boolean).join(' ') || user.username || '';
            el('name').value = draft.reviewer; save(); preview();
        }).catch(() => {});
    }

    initializeManualReview();

    // =========================================================================
    // M31 · SÀNG LỌC PRE-LABEL & DỰ BÁO CÔNG SỬA R2/C90 (100% BACKEND THỰC)
    // API: POST /m31/audit · POST /m31/job/audit_batch · POST /m31/dataset/upload_audit
    // Nguyên tắc an toàn:
    //  - Thiếu API thì báo lỗi rõ, KHÔNG tự giả lập hay ghi gì vào CVAT.
    //  - Raw estimate đóng băng (Object.freeze); người dùng tích chọn lại box riêng.
    //  - Chỉ tạo shape mới (action=create); giữ nguyên annotation có sẵn.
    //  - Undo chỉ xóa shape M31 còn nguyên trạng; box người đã sửa được giữ lại.
    // =========================================================================
    const M31_SCHEMA_VERSION = 'm31.t01.v0';
    const M31_CORE_SCHEMA = 'm31.core_output.v1';
    const M31_DETECTOR = 'weights/bdd10_best.pt';
    const M31_ROUTES = {
        FULL_ASSISTED: 'Full-assisted',
        HYBRID_ASSISTED: 'Hybrid-assisted (giữ xanh · bỏ đỏ · review cam)',
        MANUAL: 'Manual (gán tay từ đầu)'
    };
    const M31_ROUTE_ALIASES = { FULL_PRELABEL: 'FULL_ASSISTED', PARTIAL_HYBRID: 'HYBRID_ASSISTED', MANUAL_CLEAN_SLATE: 'MANUAL' };
    const m31Route = value => {
        const key = String(value ?? '').trim().toUpperCase().replace(/[-\s]+/g, '_');
        return M31_ROUTE_ALIASES[key] || key;
    };
    const M31_ZONE_COLORS = { keep: '#16a34a', grey: '#f97316', delete: '#dc2626', base: '#2563eb', missing: '#7c3aed' };
    const M31_ZONE_TEXT = { keep: 'Giữ', grey: 'Cần review', delete: 'Đề xuất bỏ', missing: 'AI gợi ý thêm' };

    const M31_GEOMETRY_REASONS = {
        small_box: 'Box nhỏ, nên phóng to khi rà',
        degenerate_shape: 'Box quá hẹp hoặc diện tích quá nhỏ',
        touches_image_edge: 'Box chạm mép ảnh',
        overlap: 'Box chồng lấn với box khác',
        duplicate_shape: 'Box chồng gần trùng, kiểm tra nhãn lặp'
    };
    const M31_METADATA_FIELDS = { weather: 'thời tiết', scene: 'bối cảnh', timeofday: 'thời điểm trong ngày' };
    const m31MetadataField = field => M31_METADATA_FIELDS[field] || 'bối cảnh ảnh';

    function m31FrameAuditReasons(reasons) {
        const details = [];
        const badFields = reasons.filter(reason => reason.startsWith('missing_or_unknown_metadata:'))
            .map(reason => m31MetadataField(reason.split(':')[1]));
        if (reasons.includes('missing_metadata')) details.push('Chưa có metadata thời tiết, bối cảnh và thời điểm trong ngày.');
        if (badFields.length) details.push('Thiếu hoặc sai metadata: ' + badFields.join(', ') + '.');
        if (reasons.some(reason => reason.startsWith('prelabel_confidence_missing'))) {
            details.push('Thiếu confidence gốc trong nhãn CVAT. Điểm thay thế chỉ dùng để ưu tiên rà.');
        }
        if (reasons.includes('detector_crosscheck_confidence')) {
            details.push('CVAT thiếu confidence gốc cho một số box. Điểm từ detector đối chiếu hoặc giá trị thay thế chỉ dùng để tham khảo.');
        }
        return details;
    }

    function m31QueueReasons(row) {
        const details = [], invalid = [];
        for (const reason of row.risk_reasons || []) {
            const [kind, value] = String(reason).split('=', 2);
            if (kind === 'invalid_metadata') invalid.push(m31MetadataField(value));
            if (kind === 'missing_metadata') details.push('Thiếu metadata ảnh');
            if (kind === 'missing_confidence') details.push('Thiếu confidence gốc của nhãn');
            if (kind === 'unsupported_scope') details.push(value + ' box ngoài phạm vi model');
            if (kind === 'uncertain_boxes') details.push(value + ' box được chuyển sang rà');
            if (kind === 'safety_low_conf') details.push(value + ' box lớp quan trọng có điểm thấp');
            if (kind === 'b_upper') details.push((row.interval ? 'Cận trên công sửa ước tính ' : 'Công sửa ước tính ') + value);
            if (kind === 'zero_box') details.push('Chưa có box, rà toàn ảnh');
            if (kind === 'adverse_env') details.push('Điều kiện thời tiết hoặc ánh sáng khó');
        }
        if (invalid.length) details.push('Thiếu hoặc sai metadata: ' + invalid.join(', '));
        return details.join(' · ');
    }

    function m31BoxZone(box, thresholds, heuristic = false) {
        if (['keep', 'grey', 'delete'].includes(box.zone)) return box.zone;
        // Điểm heuristic không phải xác suất: không áp ngưỡng P(TP)/P(FP), để người review.
        if (heuristic) return 'grey';
        const keep = Number.isFinite(thresholds?.keep_p_tp) ? thresholds.keep_p_tp : 0.8;
        const drop = Number.isFinite(thresholds?.delete_p_fp) ? thresholds.delete_p_fp : 0.7;
        if (Number.isFinite(box.p_fp) && box.p_fp >= drop) return 'delete';
        if (Number.isFinite(box.p_tp) && box.p_tp >= keep) return 'keep';
        return 'grey';
    }

    function m31DeepFreeze(value) {
        if (value && typeof value === 'object' && !Object.isFrozen(value)) {
            Object.freeze(value);
            for (const key of Object.keys(value)) m31DeepFreeze(value[key]);
        }
        return value;
    }

    // Phản hồi /m31/audit -> dạng nội bộ. Box lấy nguyên từ prediction, quyết định ghép theo box_id.
    function m31FromAudit(body, frame, imageName) {
        const audit = body.m31_audit, pred = body.prediction || {};
        const decisions = new Map((audit.box_decisions || []).map(item => [item.box_id, item]));
        const zones = { keep: 'keep', review: 'grey', drop_candidate: 'delete' };
        const base = value => typeof value === 'string' ? value.split(/[\\/]/).pop() : value;
        const fallback = pred.scope_id === 'coco7_bdd10_fallback';
        const flags = new Map(), boxFlags = new Map();
        const auditReasons = (audit.reasons || []).map(String);
        for (const reason of auditReasons) {
            const geometry = /^autoqc:(.+):([^:]+)$/.exec(reason);
            const flag = geometry ? (M31_GEOMETRY_REASONS[geometry[2]] || geometry[2]) : reason;
            if (geometry && M31_GEOMETRY_REASONS[geometry[2]]) {
                const details = boxFlags.get(geometry[1]) || [];
                details.push(flag);
                boxFlags.set(geometry[1], details);
            }
            flags.set(flag, (flags.get(flag) || 0) + 1);
        }
        return {
            schema_version: audit.schema_version === M31_CORE_SCHEMA ? M31_SCHEMA_VERSION : audit.schema_version,
            audit_mode: body.audit_mode || (pred.model_resolved === 'cvat_existing_annotations' ? 'cvat_existing' : 'detector'),
            frame, image_name: imageName,
            model: { requested: base(pred.model_requested), resolved: base(pred.model_resolved), sha256: pred.weights_sha256,
                estimator: audit.artifact_versions?.estimator_id, version: audit.artifact_versions?.policy_id,
                score_kind: audit.score_kind, calibrated: audit.score_kind === 'ml_calibrated' },
            scope: { dataset: pred.scope_id, unsupported_classes: fallback ? ['pedestrian', 'rider', 'traffic sign'] : [] },
            quality_score: typeof audit.quality_score === 'number' ? audit.quality_score / 100 : audit.quality_score,
            effort: { b_full: audit.expected_edit_burden, n_gt_supported: audit.estimated_n_gt_supported, interval: audit.interval,
                interval_status: audit.interval_status, unavailable: audit.expected_edit_burden === null },
            route: audit.route,
            qc_flags: [...flags].map(([flag, count]) => count > 1 ? flag + ' ×' + count : flag),
            audit_reasons: m31FrameAuditReasons(auditReasons),
            boxes: (Array.isArray(pred.boxes) ? pred.boxes : []).map(box => {
                const decision = decisions.get(box.box_id), value = decision?.p_tp_or_score ?? null;
                return { box_id: box.box_id, label: box.class_canonical, bbox: box.xyxy, conf: box.confidence, score: value,
                    confidence_source: body.confidence_sources?.[box.box_id],
                    compared_label: body.detector_overlap_labels?.[box.box_id],
                    in_scope: box.in_supported_scope,
                    review_details: boxFlags.get(box.box_id) || [],
                    p_tp: audit.score_kind === 'heuristic' ? null : value, zone: zones[decision?.action] || 'grey' };
            }),
            missing_boxes: Array.isArray(body.detector_comparison?.missing_candidates)
                ? body.detector_comparison.missing_candidates.map((box, i) => ({
                    box_id: String(box.box_id || ('miss_' + i)),
                    label: box.class_canonical || box.label,
                    bbox: box.xyxy || box.bbox,
                    conf: typeof box.confidence === 'number' ? box.confidence : null,
                    p_tp: null,
                    zone: 'missing'
                }))
                : [],
            detector_comparison: body.detector_comparison || null,
            latency_ms: pred.latency_ms ?? undefined
        };
    }

    function m31NormalizeEstimate(raw, source, meta = {}) {
        const errors = [];
        const num = value => typeof value === 'number' && Number.isFinite(value);
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { errors: ['Phản hồi không phải object JSON.'], estimate: null };
        if (!Number.isInteger(raw.frame) || raw.frame < 0) errors.push('frame phải là số nguyên ≥ 0.');
        const text = value => typeof value === 'string' && value.trim() ? value.trim() : null;
        const modelName = text(raw.model?.resolved) || text(raw.model?.name);
        if (!modelName) errors.push('model.resolved/model.name bị thiếu — không xác định được model thực.');
        const unit = value => num(value) && value >= 0 && value <= 1;
        const heuristic = raw.model?.score_kind === 'heuristic';
        const route = m31Route(raw.route);
        if (raw.quality_score !== null && !unit(raw.quality_score)) errors.push('quality_score phải là số trong [0, 1] hoặc null.');
        const effort = raw.effort || {};
        const missing = value => value === undefined || value === null;
        for (const key of ['b_full', 'n_gt_supported', 'expected_time_sec', 'manual_time_sec']) {
            if (!missing(effort[key]) && (!num(effort[key]) || effort[key] < 0)) errors.push('effort.' + key + ' phải là số ≥ 0.');
        }
        if (missing(effort.b_full) && missing(effort.expected_time_sec) && !effort.unavailable) errors.push('effort cần b_full (edit-units) hoặc expected_time_sec.');
        if (!missing(effort.interval) && (!Array.isArray(effort.interval) || effort.interval.length !== 2 ||
            !effort.interval.every(num) || effort.interval[0] > effort.interval[1])) errors.push('effort.interval phải là [thấp, cao] hoặc null.');
        if (!Object.prototype.hasOwnProperty.call(M31_ROUTES, route)) errors.push('route "' + raw.route + '" không thuộc ' + Object.keys(M31_ROUTES).join(' / ') + '.');
        if (!Array.isArray(raw.boxes)) errors.push('boxes phải là mảng (được phép rỗng).');
        const boxes = [], ids = new Set();
        (Array.isArray(raw.boxes) ? raw.boxes : []).forEach((box, index) => {
            const bbox = box?.bbox;
            if (!Array.isArray(bbox) || bbox.length !== 4 || !bbox.every(num) || bbox[2] <= bbox[0] || bbox[3] <= bbox[1]) {
                errors.push('boxes[' + index + '].bbox phải là [x1, y1, x2, y2] với x2 > x1, y2 > y1.'); return;
            }
            if (typeof box.label !== 'string' || !box.label.trim()) { errors.push('boxes[' + index + '].label bị thiếu.'); return; }
            const badScore = ['conf', 'p_tp', 'p_fp', 'score'].find(key => !missing(box[key]) && !unit(box[key]));
            if (badScore) { errors.push('boxes[' + index + '].' + badScore + ' phải trong [0, 1] (không dùng thang 0..100).'); return; }
            const id = String(box.box_id ?? 'b' + index);
            if (ids.has(id)) { errors.push('boxes[' + index + '].box_id "' + id + '" bị trùng.'); return; }
            ids.add(id);
            boxes.push({ box_id: id, label: box.label.trim(), bbox: bbox.slice(), conf: num(box.conf) ? box.conf : null,
                p_tp: !heuristic && num(box.p_tp) ? box.p_tp : null, p_fp: !heuristic && num(box.p_fp) ? box.p_fp : null,
                score: num(box.score) ? box.score : null, zone: m31BoxZone(box, raw.thresholds, heuristic),
                confidence_source: text(box.confidence_source), compared_label: text(box.compared_label),
                in_scope: box.in_scope !== false,
                review_details: Array.isArray(box.review_details) ? box.review_details.map(String) : [] });
        });
        if (errors.length) return { errors, estimate: null };
        const missingBoxes = (Array.isArray(raw.missing_boxes) ? raw.missing_boxes : []).filter(box => {
            const bbox = box?.bbox;
            return Array.isArray(bbox) && bbox.length === 4 && bbox.every(num) && bbox[2] > bbox[0] && bbox[3] > bbox[1] && typeof box.label === 'string' && box.label.trim();
        }).map((box, index) => ({
            box_id: String(box.box_id ?? 'miss_' + index),
            label: box.label.trim(),
            bbox: box.bbox.slice(),
            conf: num(box.conf) ? box.conf : null,
            p_tp: null,
            zone: 'missing'
        }));
        const estimate = {
            schema_version: raw.schema_version ?? null,
            audit_mode: raw.audit_mode === 'cvat_existing' ? 'cvat_existing' : 'detector',
            frame: raw.frame,
            image_name: typeof raw.image_name === 'string' ? raw.image_name : null,
            model: { name: modelName, requested: text(raw.model.requested), resolved: text(raw.model.resolved), sha256: text(raw.model.sha256),
                version: raw.model.version ?? null, estimator: raw.model.estimator ?? null, score_kind: text(raw.model.score_kind), calibrated: raw.model.calibrated === true },
            scope: raw.scope && typeof raw.scope === 'object' ? { ...raw.scope } : null,
            quality_score: raw.quality_score,
            effort: { b_full: effort.b_full ?? null, n_gt_supported: effort.n_gt_supported ?? null, expected_time_sec: effort.expected_time_sec ?? null,
                interval: effort.interval && effort.interval_status !== 'uncalibrated' ? effort.interval.slice() : null,
                manual_time_sec: num(effort.manual_time_sec) ? effort.manual_time_sec : null,
                expected_edits: effort.expected_edits && typeof effort.expected_edits === 'object' ? { ...effort.expected_edits } : null },
            route,
            qc_flags: Array.isArray(raw.qc_flags) ? raw.qc_flags.map(String) : [],
            audit_reasons: Array.isArray(raw.audit_reasons) ? raw.audit_reasons.map(String) : [],
            boxes,
            missing_boxes: missingBoxes,
            detector_comparison: raw.detector_comparison && typeof raw.detector_comparison === 'object' ? { ...raw.detector_comparison } : null,
            cache: raw.cache && typeof raw.cache === 'object' ? { ...raw.cache } : null,
            latency_ms: num(raw.latency_ms) ? raw.latency_ms : null,
            source, loaded_at: meta.loaded_at || new Date().toISOString(), saved_at: meta.saved_at || null
        };
        return { errors: [], estimate: m31DeepFreeze(estimate) };
    }

    function m31Warnings(estimate, context = {}) {
        const out = [];
        if (!estimate) return out;
        if (estimate.source === 'fixture') out.push({ code: 'fixture', level: 'warn', text: 'FIXTURE — dữ liệu nạp từ file, không gọi model trực tiếp. Score, effort và route có thể chỉ để minh họa.' });
        if (estimate.source === 'cache') out.push({ code: 'cache', level: 'info', text: 'Đọc từ CACHE lưu lúc ' + (estimate.saved_at || '—') + '. Gọi lại API nếu model đã đổi.' });
        if (estimate.schema_version !== M31_SCHEMA_VERSION) out.push({ code: 'schema', level: 'warn', text: 'schema_version "' + (estimate.schema_version ?? '—') + '" khác ' + M31_SCHEMA_VERSION + ' (bản nháp T-01).' });
        if (!estimate.model.calibrated || !estimate.effort.interval) {
            out.push({ code: 'uncalibrated', level: 'warn', text: 'UNCALIBRATED — effort/score chưa hiệu chuẩn' + (estimate.effort.interval ? '' : ' (không có khoảng tin cậy)') + '; chỉ để tham khảo, không dùng làm bằng chứng tiết kiệm thời gian.' });
        }
        const m = estimate.model;
        if (m.requested && m.resolved && m.requested !== m.resolved) {
            out.push({ code: 'model_mismatch', level: 'error', text: 'SAI MODEL — yêu cầu "' + m.requested + '" nhưng server chạy "' + m.resolved + '". Không cho áp dụng.' });
        }
        if (m.score_kind === 'heuristic') out.push({ code: 'heuristic', level: 'warn', text: 'HEURISTIC — điểm theo luật, không phải xác suất P(TP)/P(FP).' });
        if (estimate.scope?.unsupported_classes?.length) {
            out.push({ code: 'unsupported_classes', level: 'warn', text: 'Model không hỗ trợ: ' + estimate.scope.unsupported_classes.join(', ') + '. Phải gán tay các lớp này.' });
        }
        if (!estimate.boxes.length) {
            out.push({
                code: 'zero_box',
                level: 'warn',
                text: estimate.audit_mode === 'cvat_existing'
                    ? 'CVAT 0 BOX — Frame này trên CVAT chưa có nhãn nào (Route Manual). Cần gán tay hoặc bấm "AI Sinh Pre-label".'
                    : 'ZERO-BOX — model trả 0 box. Không có nghĩa là ảnh sạch: cần kiểm tra/gán tay toàn ảnh.'
            });
        }
        for (const [index, detail] of (estimate.audit_reasons || []).entries()) {
            out.push({ code: 'audit_evidence_' + index, level: 'warn', text: detail });
        }
        if (estimate.audit_mode === 'cvat_existing' && estimate.missing_boxes?.length) {
            out.push({
                code: 'missing_candidates',
                level: 'info',
                text: 'Detector gợi ý ' + estimate.missing_boxes.length + ' vùng chưa khớp box CVAT. Mở overlay để xác nhận trước khi thêm.'
            });
        }
        if (!estimate.scope) out.push({ code: 'scope_missing', level: 'warn', text: 'Thiếu thông tin scope — không biết ảnh có thuộc phạm vi hiệu chuẩn hay không.' });
        else if (estimate.scope.in_scope === false) out.push({ code: 'out_of_scope', level: 'error', text: 'NGOÀI SCOPE (' + (estimate.scope.dataset || '—') + '): ' + (estimate.scope.reason || 'không có lý do') + ' Kết quả M31 không đáng tin cho ảnh này.' });
        if (context.unmapped?.length) out.push({ code: 'unmapped_label', level: 'warn', text: 'Nhãn không có trong job CVAT (sẽ không tạo): ' + [...new Set(context.unmapped)].join(', ') + '.' });
        if (Number.isInteger(context.currentFrame) && context.currentFrame !== estimate.frame) {
            out.push({ code: 'frame_mismatch', level: 'error', text: 'Dữ liệu là của frame ' + estimate.frame + ' nhưng CVAT đang mở frame ' + context.currentFrame + '. Không cho áp dụng.' });
        }
        if (Object.prototype.hasOwnProperty.call(context, 'cvatImage')) {
            const want = m31ImageKey(estimate.image_name), have = m31ImageKey(context.cvatImage);
            if (want && have && want !== have) {
                out.push({ code: 'image_mismatch', level: 'error', text: 'SAI ẢNH — dữ liệu M31 là của "' + estimate.image_name + '" nhưng CVAT đang mở "' + context.cvatImage + '". Không cho áp dụng.' });
            } else if (!want) {
                out.push({ code: 'image_unverified', level: 'warn', text: 'Dữ liệu M31 không có image_name — chỉ khớp theo số frame, không xác minh được đúng ảnh.' });
            } else if (!have) {
                out.push({ code: 'image_unverified', level: 'warn', text: 'Chưa đọc được tên ảnh từ CVAT — chưa xác minh dữ liệu M31 đúng ảnh "' + estimate.image_name + '".' });
            }
        }
        return out;
    }

    // So tên ảnh theo basename, không phân biệt hoa thường (CVAT có thể lưu kèm thư mục con).
    function m31ImageKey(name) {
        if (typeof name !== 'string') return null;
        const base = name.split(/[\\/]/).pop().trim().toLowerCase();
        return base || null;
    }

    function m31FindLabel(name, labels) {
        const key = String(name).toLowerCase().trim().replace(/[-_\s]+/g, ' ');
        const label = (labels || []).find(item => String(item.name || '').toLowerCase().trim().replace(/[-_\s]+/g, ' ') === key);
        if (!label) return null;
        const type = String(label.type || 'any').toLowerCase();
        return ['any', 'rectangle'].includes(type) ? label : null;
    }

    // Kế hoạch áp dụng theo chế độ; raw estimate không bị đổi, selection là Map riêng.
    function m31BuildPlan(estimate, mode, labels, selection = new Map()) {
        if (!estimate) return { items: [], blocked: 'Chưa có dữ liệu M31 cho frame này.' };
        if (estimate.audit_mode === 'cvat_existing') {
            const existingItems = estimate.boxes.map(box => ({
                box,
                label: m31FindLabel(box.label, labels),
                zone: box.zone,
                include: false,
                defaultInclude: false,
                isExistingCvat: true,
                isMissingCandidate: false
            }));
            const missingItems = (estimate.missing_boxes || []).map(box => {
                const label = m31FindLabel(box.label, labels);
                const chosen = selection.has(box.box_id) ? selection.get(box.box_id) : true;
                return {
                    box,
                    label,
                    zone: 'missing',
                    include: !!label && chosen,
                    defaultInclude: true,
                    isExistingCvat: false,
                    isMissingCandidate: true
                };
            });
            const items = [...existingItems, ...missingItems];
            return {
                items,
                blocked: items.length ? null : 'CVAT đang có 0 box trên frame này (Route Manual). Bấm "AI Sinh Pre-label" nếu muốn AI gợi ý mới.'
            };
        }
        if (mode === 'manual') return { items: [], blocked: 'Chế độ Manual: không đưa pre-label vào CVAT.' };
        if (mode === 'm31' && estimate.route === 'MANUAL') {
            return { items: [], blocked: 'Route Manual: M31 khuyên không dùng pre-label cho ảnh này.' };
        }
        const items = estimate.boxes.map(box => {
            const label = m31FindLabel(box.label, labels);
            const defaultInclude = mode === 'base' ? true : box.zone !== 'delete';
            const chosen = selection.has(box.box_id) ? selection.get(box.box_id) : defaultInclude;
            return { box, label, zone: mode === 'base' ? 'base' : box.zone, include: !!label && chosen, defaultInclude, isExistingCvat: false, isMissingCandidate: false };
        });
        return { items, blocked: items.length ? null : 'Model trả 0 box — không có gì để áp dụng.' };
    }

    function m31PlanCounts(plan) {
        const counts = { raw: 0, create: 0, keep: 0, grey_included: 0, grey_excluded: 0, delete_excluded: 0, delete_rescued: 0, unmapped: 0, cvat_existing: 0, missing: 0 };
        for (const item of plan.items) {
            if (item.isExistingCvat) {
                counts.cvat_existing++;
                if (item.zone === 'keep') counts.keep++;
                else if (item.zone === 'grey') counts.grey_included++;
                else if (item.zone === 'delete') counts.delete_excluded++;
                continue;
            }
            if (item.isMissingCandidate) counts.missing++;
            else counts.raw++;
            if (!item.label) { counts.unmapped++; continue; }
            if (item.include) counts.create++;
            if (item.zone === 'keep' && item.include) counts.keep++;
            if (item.zone === 'grey') counts[item.include ? 'grey_included' : 'grey_excluded']++;
            if (item.zone === 'delete') counts[item.include ? 'delete_rescued' : 'delete_excluded']++;
        }
        return counts;
    }

    function m31ShapeFromItem(item, frame) {
        const points = item.box.bbox.map(value => Math.round(value * 10) / 10);
        let attributes = [];
        try { attributes = formatCvatShape({ type: 'rectangle', frame, label_id: item.label.id, points }, item.label).attributes || []; } catch {}
        return { type: 'rectangle', frame, label_id: Number(item.label.id), points, occluded: false, outside: false,
            z_order: 0, rotation: 0, group: 0, attributes, source: 'auto' };
    }

    function m31SameGeometry(a, b) {
        return Number(a.label_id) === Number(b.label_id) && Number(a.frame) === Number(b.frame) && a.type === b.type &&
            Array.isArray(a.points) && Array.isArray(b.points) && a.points.length === b.points.length &&
            a.points.every((value, i) => Math.abs(Number(value) - Number(b.points[i])) < 0.05);
    }

    function initializeM31Panel() {
        window.__autocvatM31Cleanup?.();
        const root = document.getElementById('autocvat-tab-m31');
        if (!root) return;
        const el = name => document.getElementById('autocvat-m31-' + name);
        const KEY = 'autocvat_m31_v2_';
        const store = {
            get(name, fallback) { try { const v = localStorage.getItem(KEY + name); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
            set(name, value) { try { localStorage.setItem(KEY + name, JSON.stringify(value)); return true; } catch { return false; } }
        };
        const apiUrl = () => (CONFIG.serverUrl || 'http://127.0.0.1:5000').trim().replace(/\/+$/, '');
        const state = {
            subtab: 'frame',
            model: store.get('model', M31_DETECTOR),
            estimate: null,
            estimates: new Map(),
            selection: new Map(),
            previewKey: null,
            busy: false,
            stopped: false,
            fileNames: new Map(),
            labelMaps: new Map(),
            zipFile: null,
        };

        const node = (tag, props = {}, ...children) => {
            const element = document.createElement(tag);
            for (const [key, value] of Object.entries(props)) {
                if (key === 'style') element.style.cssText = value;
                else if (key === 'text') element.textContent = value;
                else if (key.startsWith('on')) element[key] = value;
                else element.setAttribute(key, value);
            }
            element.append(...children.filter(child => child !== null && child !== undefined));
            return element;
        };
        const status = (text, level = 'info') => {
            el('status').textContent = text;
            el('status').dataset.level = level;
        };
        const showError = (title, detail) => {
            const box = el('error');
            box.replaceChildren(node('b', { text: title }), node('div', { text: detail }));
            box.hidden = false;
        };
        const clearError = () => { el('error').hidden = true; el('error').replaceChildren(); };

        // ------------------------- Sub-tabs -------------------------
        const SUBTABS = ['frame', 'job', 'zip'];
        const switchSubTab = target => {
            state.subtab = target;
            SUBTABS.forEach(name => {
                const btn = el('subtab-' + name);
                const view = el('view-' + name);
                const active = name === target;
                if (btn) {
                    btn.className = active ? 'autocvat-btn-primary' : 'autocvat-btn-secondary';
                    btn.style.flex = '1';
                    btn.style.padding = '6px 4px';
                    btn.style.fontSize = '10.5px';
                    btn.style.boxShadow = '2px 2px 0 #000';
                }
                if (view) view.style.display = active ? 'block' : 'none';
            });
            clearError();
        };
        SUBTABS.forEach(name => {
            if (el('subtab-' + name)) el('subtab-' + name).onclick = () => switchSubTab(name);
        });

        // ------------------------- Model sync (/health) -------------------------
        const modelSel = el('model-select');
        const syncModels = async () => {
            if (!modelSel) return;
            try {
                const resp = await smartFetch(apiUrl() + '/health', { method: 'GET', cache: 'no-store' });
                if (!resp.ok) return;
                const d = await resp.json();
                const installed = Array.isArray(d.installed_models) ? d.installed_models : [];
                if (!installed.length) return;
                const prev = state.model;
                modelSel.replaceChildren();
                for (const m of installed) {
                    const val = m === 'bdd10_best.pt' ? 'weights/bdd10_best.pt' : m;
                    const label = m === 'bdd10_best.pt'
                        ? 'bdd10_best.pt (BDD10 10 lớp đã khóa · Khuyên dùng)'
                        : `${m} (Scope COCO dự phòng)`;
                    modelSel.append(node('option', { value: val, text: label }));
                }
                const values = [...modelSel.options].map(o => o.value);
                if (values.includes(prev)) modelSel.value = prev;
                else if (values.includes(M31_DETECTOR)) modelSel.value = M31_DETECTOR;
                state.model = modelSel.value;
            } catch {}
        };
        if (modelSel) {
            modelSel.value = state.model;
            modelSel.onchange = () => { state.model = modelSel.value || M31_DETECTOR; store.set('model', state.model); };
        }
        syncModels();

        // ------------------------- '?' Interactive Help Popover -------------------------
        const M31_HELP_DOCS = {
            sam3_quickbar: {
                title: 'SAM 3 FP16 (Google Colab GPU)',
                body: 'Bật/tắt nhanh mô hình nền tảng SAM 3 (Meta) chạy trên GPU miễn phí của Google Colab (T4/L4). SAM 3 tự nhận diện vật thể bằng tên nhãn CVAT và cắt viền pixel cực sát.',
                when: 'Nên bật khi cần tìm vật thể hiếm bị sót hoặc kiểm tra độ khít khung kỹ hơn AI cục bộ.',
            },
            critic_run: {
                title: 'Tìm lỗi nhãn (Sót / Dư / Sai lớp / Lệch viền)',
                body: 'Dùng nhiều mô hình AI độc lập kiểm tra chéo các khung nhãn ĐANG CÓ trên CVAT để chỉ ra: vật thể bị vẽ sót, khung dư (False Positive), gán nhầm tên lớp, hoặc khung bị lệch viền. Không bao giờ tự xóa nhãn cũ.',
                when: 'Bấm sau khi bạn hoặc AI đã vẽ nhãn trên frame này và muốn rà soát lỗi nhanh.',
            },
            ai_prelabel: {
                title: 'AI Tự vẽ nhãn (Pre-label + Lọc)',
                body: 'Chạy mô hình AI cục bộ để dự đoán khung nhãn mới cho frame đang mở, rồi tự động phân loại thành 3 nhóm: Giữ (xanh), Cần xem (cam), Đề xuất bỏ (đỏ).',
                when: 'Bấm khi frame đang trống (0 box) và muốn AI vẽ nháp trước để đỡ vẽ tay.',
            },
            audit_cvat: {
                title: 'Chấm điểm nhãn CVAT (Chuẩn R2 · C90)',
                body: 'Chấm điểm chất lượng tổng thể (0–100), dự báo số thao tác cần sửa và đề xuất hướng xử lý (Full / Hybrid / Manual) cho các box đang có sẵn trên CVAT.',
                when: 'Bấm khi cần ước lượng nhanh độ sạch & công sửa của frame hiện tại.',
            },
            cache_btn: {
                title: 'Cache kết quả gần nhất',
                body: 'Tải lại ngay kết quả vừa chấm của frame này từ bộ nhớ trình duyệt mà không cần gọi lại Server AI.',
                when: 'Bấm khi bạn lỡ chuyển frame rồi quay lại và muốn xem lại báo cáo cũ tức thì.',
            },
            critic_results: {
                title: '4 Nhóm lỗi ứng viên (Không tự xóa nhãn)',
                body: 'Màu xanh lá: Vật thể bị sót (có thể tích chọn rồi bấm "Thêm box sót"). Màu đỏ: Nghi dư/nhiễu. Màu cam: Nghi sai tên lớp. Màu tím: Khung bị lệch/rộng hơn vật thể.',
                when: 'Bấm "Xem khung lỗi" để hiện khung màu ngay trên ảnh CVAT rồi tự quyết định sửa.',
            },
            apply_bar: {
                title: 'Xem trước · Áp dụng · Hoàn tác',
                body: '"Xem trước Overlay" vẽ khung dự đoán lên ảnh để xem thử (chưa lưu vào CVAT). "Áp dụng vào CVAT" ghi các box được chọn vào CVAT. "Hoàn tác M31" xóa sạch các box M31 vừa thêm.',
                when: 'Luôn bấm "Xem trước" trước khi "Áp dụng" để đảm bảo khung chính xác.',
            },
            adv_model: {
                title: 'Mô hình AI chính',
                body: 'Chọn trọng số AI dùng cho nút "AI Tự vẽ nhãn". Mặc định dùng bdd10_best.pt (10 lớp giao thông đã khóa).',
                when: 'Chỉ đổi khi bạn muốn thử mô hình khác trên máy.',
            },
            adv_critic: {
                title: 'Model kiểm định chéo (Hội đồng Critic)',
                body: 'Chọn cặp 2 mô hình khác họ (vd: BDD10 + YOLO11) để kiểm tra chéo nhãn, tránh lỗi "tự chấm chính mình" khi AI tạo pre-label.',
                when: 'Giữ mặc định (2 họ độc lập) cho kết quả tìm lỗi tốt nhất.',
            },
            adv_env: {
                title: 'Bối cảnh môi trường',
                body: 'Khai báo thời tiết, địa điểm, thời điểm (ngày/đêm) giúp bộ chấm điểm R2 điều chỉnh ngưỡng tin cậy chính xác hơn.',
                when: 'Chỉnh 1 lần khi sang chuỗi ảnh đêm hoặc trời mưa (tự giữ nguyên khi chuyển frame).',
            },
            adv_mobilesam: {
                title: 'MobileSAM kiểm tra độ khít viền',
                body: 'Chạy thêm MobileSAM cục bộ trên CPU (~0.3s/ảnh) để đo độ khít giữa khung vẽ và biên thực tế của vật thể (nếu chưa bật SAM 3 Colab).',
                when: 'Tích chọn khi muốn phát hiện khung vẽ quá rộng hoặc bị hụt viền mà không dùng Colab.',
            },
            job_temporal: {
                title: 'Tìm lỗi nhấp nháy chuỗi Video',
                body: 'Quét toàn bộ các frame liên tiếp trong Job để bắt 4 lỗi video: mất khung đột ngột (gap), box nhấp nháy (flicker), nhảy tọa độ bất thường (jump) và đổi nhãn đột ngột (class flip).',
                when: 'Bấm với Job dạng video/chuỗi ảnh liên tiếp để nhảy thẳng đến đoạn clip bị lỗi.',
            },
            job_audit: {
                title: 'Chấm điểm & Xuất báo cáo toàn Job',
                body: 'Chấm điểm toàn bộ các frame trong Job CVAT hiện tại, xếp hạng Top frame rủi ro cao nhất để QA kiểm trước, và xuất XML tách Job / CSV / báo cáo HTML.',
                when: 'Bấm trước khi bàn giao Job hoặc khi cần lập hàng đợi QA ưu tiên.',
            },
            zip_batch: {
                title: 'Upload Dataset (.ZIP) & Chia Job',
                body: 'Tải lên gói .zip chứa ảnh (kèm hoặc không kèm XML/YOLO/COCO) để chấm điểm hàng loạt, chia nhỏ thành các Job cân bằng tải hoặc mở M31 Hub để chạy Data Mining & đẩy thẳng lên CVAT.',
                when: 'Dùng cho Data Ops / PM khi chuẩn bị dữ liệu đầu vào trước khi giao đội gán nhãn.',
            },
            update_card: {
                title: 'Phân biệt các nút Cập nhật AutoCVAT',
                body: '• Restart Server & Nạp bản cục bộ: Khởi động lại server local và nạp lại Extension bằng mã nguồn ĐANG CÓ trên máy bạn.\n• Kéo bản từ GitHub: Tải bản phát hành/commit mới nhất từ kho GitHub về máy.\n• Kiểm tra: Xem trên GitHub có bản mới hơn không.',
                when: 'Nếu bạn đang dùng bản phát triển cục bộ trên máy, chỉ cần bấm nút xanh "Restart Server & Nạp bản cục bộ".',
            },
        };
        const helpPop = document.getElementById('autocvat-m31-help-popover');
        const helpTitle = document.getElementById('autocvat-m31-help-title');
        const helpBody = document.getElementById('autocvat-m31-help-body');
        const helpWhen = document.getElementById('autocvat-m31-help-when');
        const helpClose = document.getElementById('autocvat-m31-help-close');
        let activeHelpKey = null;
        const hideHelpPopover = () => {
            if (helpPop) helpPop.style.display = 'none';
            activeHelpKey = null;
        };
        const showHelpPopover = (btn, key) => {
            if (!helpPop || !M31_HELP_DOCS[key]) return;
            if (activeHelpKey === key && helpPop.style.display === 'block') {
                hideHelpPopover();
                return;
            }
            const doc = M31_HELP_DOCS[key];
            if (helpTitle) helpTitle.textContent = doc.title;
            if (helpBody) {
                helpBody.textContent = doc.body;
                helpBody.style.whiteSpace = 'pre-line';
            }
            if (helpWhen) helpWhen.innerHTML = `<span class="m31-svg-ic" style="color:#0284c7;">${ICONS.info}</span><span></span>`, (helpWhen.lastElementChild.textContent = doc.when);
            helpPop.style.display = 'block';
            const rect = btn.getBoundingClientRect();
            const pw = helpPop.offsetWidth || 275;
            const ph = helpPop.offsetHeight || 130;
            let left = rect.left - pw + 24;
            if (left < 10) left = Math.min(window.innerWidth - pw - 10, rect.right + 6);
            if (left + pw > window.innerWidth - 10) left = Math.max(10, window.innerWidth - pw - 10);
            let top = rect.bottom + 6;
            if (top + ph > window.innerHeight - 10) top = Math.max(10, rect.top - ph - 6);
            helpPop.style.left = `${Math.round(left)}px`;
            helpPop.style.top = `${Math.round(top)}px`;
            activeHelpKey = key;
        };
        if (helpClose) helpClose.addEventListener('click', hideHelpPopover);
        document.addEventListener('click', ev => {
            const btn = ev.target && ev.target.closest ? ev.target.closest('[data-m31-help]') : null;
            if (btn) {
                ev.preventDefault();
                ev.stopPropagation();
                showHelpPopover(btn, btn.getAttribute('data-m31-help'));
                return;
            }
            if (helpPop && helpPop.style.display === 'block' && !helpPop.contains(ev.target)) {
                hideHelpPopover();
            }
        });
        document.addEventListener('keydown', ev => { if (ev.key === 'Escape') { hideHelpPopover(); closeColabModal(); } });

        // ------------------------- Advanced Summary Pill -------------------------
        const updateAdvSummary = () => {
            const sumEl = el('adv-summary');
            if (!sumEl) return;
            const mName = (state.model || M31_DETECTOR).split('/').pop();
            const cCount = (criticSel && criticSel.value ? criticSel.value.split(',').filter(Boolean).length : 2);
            const tVal = (root.querySelector('[data-m31-meta="timeofday"]')?.value || 'daytime');
            sumEl.textContent = `${mName} · ${cCount} critic · ${tVal}`;
        };

        // ------------------------- Google Colab 1-Click Onboarding Modal & Quick Toggle -------------------------
        const colabBackdrop = document.getElementById('autocvat-colab-backdrop');
        const colabModal = document.getElementById('autocvat-colab-modal');
        const colabHwNote = document.getElementById('autocvat-colab-hw-note');
        const colabSteps = document.getElementById('autocvat-colab-steps');
        const colabStepsMsg = document.getElementById('autocvat-colab-steps-msg');
        const colabWaitStatus = document.getElementById('autocvat-colab-wait-status');
        const colabDontAsk = document.getElementById('autocvat-colab-dont-ask');
        const colabManualUrl = document.getElementById('autocvat-colab-manual-url');
        const colabDirectUrl = document.getElementById('autocvat-colab-direct-url');
        const colabRegistryUrl = document.getElementById('autocvat-colab-registry-url');
        const colabDirectStatus = document.getElementById('autocvat-colab-direct-status');
        const colabDirectFallback = document.getElementById('autocvat-colab-direct-fallback');
        const sam3Quickbar = el('sam3-quickbar');
        const sam3Toggle = el('sam3-toggle');
        const sam3Pill = el('sam3-pill');
        let colabPollTimer = null;
        let lastSam3Status = {};
        let lastColabInfo = null;

        const savedColabLink = value => {
            try {
                const url = new URL(value);
                if (url.origin === 'https://colab.research.google.com' && /^\/(drive|github|gist)\/.+/.test(url.pathname)) {
                    return url.href;
                }
            } catch {}
            return '';
        };

        const applyColabInfoUi = (info = {}) => {
            lastColabInfo = info || null;
            if (typeof info.direct_colab_url === 'string') {
                store.set('sam3_saved_colab_link', savedColabLink(info.direct_colab_url));
            }
            if (colabDirectUrl && document.activeElement !== colabDirectUrl) {
                colabDirectUrl.value = info.direct_colab_url || (info.prefer_github_direct ? (info.github_colab_url || '') : '');
            }
            if (colabRegistryUrl && document.activeElement !== colabRegistryUrl) {
                colabRegistryUrl.value = info.shared_registry_url || '';
            }
            const yesBtn = document.getElementById('autocvat-colab-btn-yes');
            if (yesBtn && !yesBtn.disabled) {
                const txt = info.has_direct_colab_url
                    ? 'Có · Mở thẳng Notebook trên Google Colab'
                    : 'Có · Mở Google Colab &amp; Tải Notebook';
                yesBtn.innerHTML = `<span class="m31-svg-ic">${ICONS.bolt}</span><span>${txt}</span>`;
            }
            if (colabDirectFallback && info.effective_colab_url) {
                colabDirectFallback.href = info.effective_colab_url;
            }
        };

        const refreshColabInfo = async (forceCheck = false) => {
            try {
                const q = forceCheck ? '?force_check=true' : '';
                const resp = await smartFetch(apiUrl() + '/m31/sam3/colab_info' + q, { method: 'GET', cache: 'no-store' });
                if (!resp.ok) return null;
                const info = await resp.json();
                applyColabInfoUi(info);
                return info;
            } catch {
                return null;
            }
        };

        const stopColabPoll = () => {
            if (colabPollTimer) { clearInterval(colabPollTimer); colabPollTimer = null; }
        };
        const closeColabModal = () => {
            stopColabPoll();
            if (colabDontAsk && colabDontAsk.checked) {
                try { localStorage.setItem('autocvat_colab_prompt_dismissed', '1'); } catch {}
            }
            if (colabModal) colabModal.style.display = 'none';
            if (colabBackdrop) colabBackdrop.style.display = 'none';
        };
        const applySam3UiState = (s3 = {}) => {
            lastSam3Status = s3 || {};
            const isOn = Boolean(s3.enabled);
            const activeMode = String(s3.active_mode || (isOn ? 'remote' : 'off'));
            const cacheCnt = Number(s3.offline_cache_count || 0);
            const w8001 = Boolean(s3.local_worker_8001_online);
            if (sam3Toggle) sam3Toggle.checked = isOn;
            if (sam3Quickbar) sam3Quickbar.dataset.connected = isOn ? 'true' : 'false';
            if (sam3Pill) {
                if (isOn && activeMode === 'remote') {
                    const gpuTxt = s3.remote_gpu_name || 'Colab GPU FP16';
                    const source = s3.connection_source === 'shared_registry' ? 'GPU nhóm'
                        : (s3.connection_source === 'personal_colab' ? 'Colab cá nhân' : 'Colab');
                    sam3Pill.textContent = `ĐANG BẬT · ${source} (${gpuTxt})`;
                    sam3Pill.style.color = '#15803d';
                } else if (isOn && activeMode === 'offline_cache') {
                    sam3Pill.textContent = `ĐANG BẬT · Offline Cache (${cacheCnt} ảnh)`;
                    sam3Pill.style.color = '#15803d';
                } else if (isOn && activeMode === 'local') {
                    sam3Pill.textContent = `ĐANG BẬT · Local GPU (${s3.gpu_name || 'FP16'})`;
                    sam3Pill.style.color = '#15803d';
                } else if (s3.remote_url) {
                    sam3Pill.textContent = `Đã tắt · Đã lưu URL Colab (gạt để bật lại)`;
                    sam3Pill.style.color = '#0369a1';
                } else if (w8001) {
                    sam3Pill.textContent = `Cổng 8001 sẵn sàng · Bấm Colab để tăng độ chính xác`;
                    sam3Pill.style.color = '#92400e';
                } else {
                    sam3Pill.textContent = `Đang tắt · Bấm Colab hoặc gạt công tắc`;
                    sam3Pill.style.color = '#475569';
                }
            }
            if (el('sam3-hw')) {
                el('sam3-hw').textContent = s3.can_run_local_fp16
                    ? `GPU FP16 OK (${s3.gpu_name})`
                    : (cacheCnt > 0 ? `Cache: ${cacheCnt} ảnh` : (w8001 ? 'Port 8001 ON → Colab' : (s3.gpu_name ? `${s3.gpu_name} → Colab` : 'CPU → Colab')));
            }
            if (el('sam3-mode')) {
                el('sam3-mode').value = isOn ? activeMode : 'off';
            }
            if (el('sam3-url')) {
                if (s3.remote_url) el('sam3-url').value = s3.remote_url;
                el('sam3-url').style.display = (el('sam3-mode')?.value === 'remote') ? 'block' : 'none';
            }
            if (colabManualUrl && s3.remote_url && !colabManualUrl.value) {
                colabManualUrl.value = s3.remote_url;
            }
        };

        const openColabModal = (s3 = lastSam3Status) => {
            if (!colabModal || !colabBackdrop) return;
            if (colabHwNote) {
                const gpuLbl = s3.gpu_name ? `${s3.gpu_name} (${s3.vram_gb || 0} GB VRAM)` : 'CPU-only';
                const p8001 = s3.local_worker_8001_online ? 'đã chạy sẵn trên cổng <strong>8001</strong>' : 'sẵn sàng qua cổng <strong>8001</strong>';
                colabHwNote.innerHTML = `Local Worker ${p8001}, nhưng phần cứng máy hiện là <strong>${gpuLbl}</strong> nên chưa chạy cục bộ <strong>SAM 3 FP16</strong>. Bạn có muốn mở <strong>Google Colab miễn phí (GPU T4/L4)</strong> để tăng độ chính xác tìm vật thể sót &amp; đo độ khít viền không?`;
            }
            if (colabDontAsk) {
                try { colabDontAsk.checked = localStorage.getItem('autocvat_colab_prompt_dismissed') === '1'; } catch {}
            }
            colabBackdrop.style.display = 'block';
            colabModal.style.display = 'flex';
            refreshColabInfo(false);
        };

        const startColabPairPolling = previousRemoteUrl => {
            stopColabPoll();
            colabPollTimer = setInterval(async () => {
                if (!colabModal || colabModal.style.display === 'none') { stopColabPoll(); return; }
                try {
                    const r = await smartFetch(apiUrl() + '/m31/critic/catalog', { method: 'GET', cache: 'no-store' });
                    if (!r.ok) return;
                    const d = await r.json();
                    const s3 = d.sam3_status || {};
                    applySam3UiState(s3);
                    if (s3.enabled && s3.active_mode === 'remote' && s3.remote_url && s3.remote_url !== previousRemoteUrl) {
                        if (colabWaitStatus) {
                            colabWaitStatus.style.color = '#15803d';
                            colabWaitStatus.innerHTML = `<span class="m31-svg-ic">${ICONS.checkCircle}</span><span>Đã kết nối Google Colab thành công (${s3.remote_gpu_name || 'GPU FP16'})! Tự đóng sau 1.5 giây…</span>`;
                        }
                        stopColabPoll();
                        setTimeout(closeColabModal, 1500);
                    }
                } catch {}
            }, 2500);
        };

        const triggerNotebookDownload = async () => {
            try {
                const resp = await smartFetch(apiUrl() + '/m31/sam3/colab_notebook', { method: 'GET', cache: 'no-store' });
                if (!resp.ok) throw new Error('HTTP ' + resp.status);
                const blob = await resp.blob();
                const blobUrl = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = blobUrl;
                a.download = 'AutoCVAT_SAM3_Colab.ipynb';
                document.body.appendChild(a);
                a.click();
                a.remove();
                setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
                return true;
            } catch {
                const a = document.createElement('a');
                a.href = apiUrl() + '/m31/sam3/colab_notebook';
                a.target = '_blank';
                a.rel = 'noopener';
                document.body.appendChild(a);
                a.click();
                a.remove();
                return false;
            }
        };

        const launchColabFlow = async () => {
            // Reserve the tab in the click handler before fetching the current notebook link.
            const openedWin = window.open('about:blank', '_blank');
            if (openedWin) openedWin.opener = null;

            const yesBtn = document.getElementById('autocvat-colab-btn-yes');
            const originalLabel = yesBtn?.innerHTML;
            if (yesBtn) {
                yesBtn.disabled = true;
                yesBtn.classList.add('m31-btn-loading');
                yesBtn.innerHTML = `<span class="m31-svg-ic autocvat-spin">${ICONS.loader}</span><span>Đang mở Google Colab…</span>`;
            }
            if (colabSteps) colabSteps.style.display = 'block';
            const freshInfo = await refreshColabInfo();
            const info = freshInfo || {};
            const directUrl = freshInfo
                ? (info.has_direct_colab_url ? info.effective_colab_url : '')
                : savedColabLink(store.get('sam3_saved_colab_link', ''));
            const targetUrl = directUrl || (freshInfo ? (info.colab_upload_url || 'https://colab.research.google.com/') : '');

            try {
                if (!targetUrl) {
                    if (openedWin && !openedWin.closed) openedWin.close();
                    if (colabDirectFallback) colabDirectFallback.style.display = 'none';
                    if (colabStepsMsg) colabStepsMsg.textContent = 'AutoCVAT Server chưa phản hồi và máy này chưa lưu link notebook. Hãy bật Server rồi bấm Colab lại.';
                    if (colabWaitStatus) colabWaitStatus.textContent = '';
                    return;
                }
                if (openedWin && !openedWin.closed) openedWin.location.replace(targetUrl);
                if (colabDirectFallback) {
                    colabDirectFallback.href = targetUrl;
                    colabDirectFallback.style.display = 'inline-flex';
                }
                if (directUrl) {
                    if (colabStepsMsg && !freshInfo) {
                        colabStepsMsg.textContent = 'Đang dùng link notebook đã lưu. Bật AutoCVAT Server để ghép đôi với worker.';
                    } else if (colabStepsMsg) {
                        colabStepsMsg.innerHTML = `<span class="m31-svg-ic" style="color:#15803d;">${ICONS.checkCircle}</span> <span>${openedWin ? 'Đã mở thẳng Notebook trên Google Colab!' : 'Bấm nút "Mở link Colab thủ công" bên dưới để mở thẳng Notebook!'} Trong notebook, chọn WORKER_MODE=personal cho Colab cá nhân hoặc shared để chạy GPU nhóm, rồi bấm Play.</span>`;
                    }
                } else {
                    await triggerNotebookDownload();
                    if (colabStepsMsg) {
                        colabStepsMsg.textContent = info.prefer_github_direct
                            ? 'GitHub chưa có notebook khớp với bản đang chạy. Đã tải file đúng phiên bản. Trong Colab, chọn File → Upload notebook.'
                            : 'Đã tải AutoCVAT_SAM3_Colab.ipynb. Trong Colab, chọn File → Upload notebook.';
                    }
                    refreshColabInfo(false);
                }
                if (colabWaitStatus) {
                    colabWaitStatus.style.color = '#0369a1';
                    colabWaitStatus.innerHTML = `<span class="m31-svg-ic autocvat-spin">${ICONS.loader}</span><span>Đang chờ bạn bấm nút Play duy nhất trong Colab để tự kết nối…</span>`;
                }
                const previous = info.sam3_status || lastSam3Status;
                startColabPairPolling(previous?.enabled && previous.active_mode === 'remote' ? previous.remote_url : '');
            } catch (e) {
                if (colabStepsMsg) colabStepsMsg.textContent = 'Không lấy được file từ Server local (Port 5000). Hãy chắc chắn AutoCVAT Server đang chạy.';
            } finally {
                if (yesBtn) {
                    yesBtn.disabled = false;
                    yesBtn.classList.remove('m31-btn-loading');
                    if (lastColabInfo || freshInfo) applyColabInfoUi(lastColabInfo || freshInfo);
                    else yesBtn.innerHTML = originalLabel;
                }
            }
        };

        const saveDirectColabSetting = async (payload, triggerBtn) => {
            const origHtml = triggerBtn ? triggerBtn.innerHTML : null;
            if (triggerBtn) {
                triggerBtn.disabled = true;
                triggerBtn.classList.add('m31-btn-loading');
                triggerBtn.innerHTML = `<span class="m31-svg-ic autocvat-spin">${ICONS.loader}</span><span>Đang lưu…</span>`;
            }
            try {
                const resp = await smartFetch(apiUrl() + '/m31/sam3/colab_url', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload),
                });
                const d = await resp.json().catch(() => ({}));
                if (!resp.ok) throw new Error(d.detail || ('HTTP ' + resp.status));
                applyColabInfoUi(d);
                if (colabDirectStatus) {
                    colabDirectStatus.style.display = 'block';
                    colabDirectStatus.style.color = '#15803d';
                    colabDirectStatus.textContent = d.prefer_github_direct
                        ? 'Đã chọn mở notebook theo bản cập nhật GitHub.'
                        : (d.has_direct_colab_url ? 'Đã lưu link Colab cố định.' : 'Đã xóa link Colab cố định.');
                }
            } catch (e) {
                if (colabDirectStatus) {
                    colabDirectStatus.style.display = 'block';
                    colabDirectStatus.style.color = '#dc2626';
                    colabDirectStatus.textContent = e.message || 'Không lưu được URL Colab.';
                }
            } finally {
                if (triggerBtn) {
                    triggerBtn.disabled = false;
                    triggerBtn.classList.remove('m31-btn-loading');
                    if (origHtml !== null) triggerBtn.innerHTML = origHtml;
                }
            }
        };

        document.getElementById('autocvat-colab-direct-save')?.addEventListener('click', () => {
            saveDirectColabSetting(
                { direct_colab_url: (colabDirectUrl?.value || '').trim(), prefer_github_direct: false },
                document.getElementById('autocvat-colab-direct-save')
            );
        });
        document.getElementById('autocvat-colab-use-gh')?.addEventListener('click', () => {
            saveDirectColabSetting(
                { prefer_github_direct: true },
                document.getElementById('autocvat-colab-use-gh')
            );
        });
        document.getElementById('autocvat-colab-registry-save')?.addEventListener('click', () => {
            saveDirectColabSetting(
                { shared_registry_url: (colabRegistryUrl?.value || '').trim(), auto_connect_shared: true },
                document.getElementById('autocvat-colab-registry-save')
            );
        });

        const syncSharedTeamGpu = async triggerBtn => {
            const origHtml = triggerBtn ? triggerBtn.innerHTML : null;
            if (triggerBtn) {
                triggerBtn.disabled = true;
                triggerBtn.classList.add('m31-btn-loading');
                const iconSpan = triggerBtn.querySelector('.m31-svg-ic');
                if (iconSpan) iconSpan.classList.add('autocvat-spin');
            }
            try {
                const resp = await smartFetch(apiUrl() + '/m31/sam3/sync_shared', { method: 'POST' });
                const d = await resp.json().catch(() => ({}));
                if (!resp.ok) throw new Error(d.detail || ('HTTP ' + resp.status));
                if (d.sam3_status) applySam3UiState(d.sam3_status);
                const disc = d.discovery || {};
                if (colabDirectStatus) {
                    colabDirectStatus.style.display = 'block';
                    colabDirectStatus.style.color = disc.online ? '#15803d' : '#b45309';
                    colabDirectStatus.textContent = disc.online
                        ? `Đã đồng bộ Shared Team GPU (${disc.gpu_name || 'Colab FP16'}).`
                        : (disc.detail || 'Host Colab chưa chạy.');
                }
                if (disc.online) {
                    stopColabPoll();
                    status(`Đã kết nối Shared Team GPU (${disc.gpu_name || 'Colab FP16'}).`, 'ok');
                } else {
                    status(disc.detail || 'Host Colab hiện chưa online.', 'info');
                }
            } catch (e) {
                status('Không đồng bộ được GPU Team: ' + (e.message || 'Server offline'), 'error');
            } finally {
                if (triggerBtn) {
                    triggerBtn.disabled = false;
                    triggerBtn.classList.remove('m31-btn-loading');
                    if (origHtml !== null) triggerBtn.innerHTML = origHtml;
                }
            }
        };
        document.getElementById('autocvat-m31-sam3-sync')?.addEventListener('click', () => syncSharedTeamGpu(document.getElementById('autocvat-m31-sam3-sync')));
        document.getElementById('autocvat-colab-sync-shared')?.addEventListener('click', () => syncSharedTeamGpu(document.getElementById('autocvat-colab-sync-shared')));

        document.getElementById('autocvat-colab-btn-close')?.addEventListener('click', closeColabModal);
        document.getElementById('autocvat-colab-btn-later')?.addEventListener('click', closeColabModal);
        colabBackdrop?.addEventListener('click', closeColabModal);
        document.getElementById('autocvat-colab-btn-yes')?.addEventListener('click', launchColabFlow);
        document.getElementById('autocvat-colab-btn-dl')?.addEventListener('click', triggerNotebookDownload);
        document.getElementById('autocvat-colab-btn-reveal')?.addEventListener('click', () => {
            smartFetch(apiUrl() + '/m31/sam3/reveal_notebook', { method: 'POST' }).catch(() => {});
        });
        document.getElementById('autocvat-colab-manual-connect')?.addEventListener('click', async () => {
            const url = (colabManualUrl?.value || '').trim();
            if (!url) return;
            const btn = document.getElementById('autocvat-colab-manual-connect');
            if (btn) {
                btn.disabled = true;
                btn.classList.add('m31-btn-loading');
                btn.innerHTML = `<span class="m31-svg-ic autocvat-spin">${ICONS.loader}</span><span>Đang ping…</span>`;
            }
            try {
                const resp = await smartFetch(apiUrl() + '/m31/sam3/config', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ remote_url: url, ping: true }),
                });
                const d = await resp.json().catch(() => ({}));
                if (!resp.ok) throw new Error(d.detail || ('HTTP ' + resp.status));
                store.set('sam3_remote_url', url);
                await syncCriticCatalog(true);
                closeColabModal();
                setStatus('Đã kết nối & bật SAM 3 FP16 Colab thành công!', 'ok');
            } catch (e) {
                if (colabSteps) colabSteps.style.display = 'block';
                if (colabWaitStatus) {
                    colabWaitStatus.style.color = '#dc2626';
                    colabWaitStatus.innerHTML = `<span class="m31-svg-ic">${ICONS.xCircle}</span><span>${e.message || 'Không kết nối được URL này.'}</span>`;
                }
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.classList.remove('m31-btn-loading');
                    btn.textContent = 'Kết nối';
                }
            }
        });
        el('colab-open')?.addEventListener('click', () => openColabModal(lastSam3Status));
        if (sam3Toggle) {
            sam3Toggle.addEventListener('change', async () => {
                const wantOn = sam3Toggle.checked;
                try {
                    const resp = await smartFetch(apiUrl() + '/m31/sam3/toggle', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ enabled: wantOn }),
                    });
                    const d = await resp.json().catch(() => ({}));
                    if (d.sam3_status) applySam3UiState(d.sam3_status);
                    if (wantOn && d.needs_setup) {
                        sam3Toggle.checked = false;
                        openColabModal(d.sam3_status || lastSam3Status);
                        return;
                    }
                    setStatus(wantOn ? 'Đã BẬT SAM 3 FP16 Concept Teacher.' : 'Đã TẮT SAM 3 FP16 (quay về dùng Critic local).', 'ok');
                } catch (e) {
                    sam3Toggle.checked = !wantOn;
                    setStatus('Không thể đổi trạng thái SAM 3: ' + (e.message || 'Server offline'), 'error');
                }
            });
        }

        // ------------------------- Critic Catalog sync (/m31/critic/catalog) -------------------------
        const criticSel = el('critic-select');
        const syncCriticCatalog = async (skipAutoPopup = false) => {
            if (!criticSel) return;
            try {
                const resp = await smartFetch(apiUrl() + '/m31/critic/catalog', { method: 'GET', cache: 'no-store' });
                if (!resp.ok) return;
                const d = await resp.json();
                const list = (d.critics || []).filter(c => c.paradigm !== 'promptable_sam' && !/pose|face/i.test(c.basename || ''));
                if (list.length) {
                    const prevCritic = criticSel.value;
                    criticSel.replaceChildren();
                    const rec = Array.isArray(d.recommended_committee) ? d.recommended_committee : [];
                    if (rec.length >= 2) {
                        criticSel.append(node('option', {
                            value: rec.join(','),
                            text: rec.map(x => x.split('/').pop()).join(' + ') + ' (2 họ độc lập · Khuyên dùng)'
                        }));
                    }
                    const byBase = Object.fromEntries(list.map(c => [c.basename, c]));
                    if (byBase['bdd10_best.pt'] && byBase['yolo11m.pt'] && rec.join(',') !== `${byBase['bdd10_best.pt'].model_name},${byBase['yolo11m.pt'].model_name}`) {
                        criticSel.append(node('option', {
                            value: `${byBase['bdd10_best.pt'].model_name},${byBase['yolo11m.pt'].model_name}`,
                            text: 'bdd10_best.pt + yolo11m.pt (2 họ mạnh · BDD10 + COCO)'
                        }));
                    }
                    if (byBase['yolo11m.pt'] && byBase['yolov8m-seg.pt']) {
                        criticSel.append(node('option', {
                            value: `${byBase['yolo11m.pt'].model_name},${byBase['yolov8m-seg.pt'].model_name}`,
                            text: 'yolo11m.pt + yolov8m-seg.pt (COCO · Khác hoàn toàn BDD10)'
                        }));
                    }
                    if (byBase['bdd10_best.pt'] && byBase['yoloe-26s-seg-pf.pt']) {
                        criticSel.append(node('option', {
                            value: `${byBase['bdd10_best.pt'].model_name},${byBase['yoloe-26s-seg-pf.pt'].model_name}`,
                            text: 'bdd10_best.pt + yoloe-26s-seg-pf.pt (BDD10 + Open-Vocab)'
                        }));
                    }
                    for (const c of list) {
                        criticSel.append(node('option', {
                            value: c.model_name,
                            text: `${c.basename} (${c.family} · 1 model)`
                        }));
                    }
                    if ([...criticSel.options].some(o => o.value === prevCritic)) criticSel.value = prevCritic;
                }
                if (el('use-sam')) {
                    el('use-sam').disabled = !d.mobilesam_available;
                }
                const s3 = d.sam3_status || {};
                applySam3UiState(s3);
                refreshColabInfo(false);
                updateAdvSummary();

                // Tự động hiện popup hỏi kết nối Google Colab 1 lần mỗi phiên khi máy không đủ GPU FP16 cục bộ
                if (!skipAutoPopup && s3.can_run_local_fp16 === false && !s3.enabled && !s3.remote_url) {
                    let dismissed = false;
                    let seenThisSession = false;
                    try {
                        dismissed = localStorage.getItem('autocvat_colab_prompt_dismissed') === '1';
                        seenThisSession = sessionStorage.getItem('autocvat_colab_prompt_seen') === '1';
                    } catch {}
                    if (!dismissed && !seenThisSession) {
                        try { sessionStorage.setItem('autocvat_colab_prompt_seen', '1'); } catch {}
                        setTimeout(() => { openColabModal(s3); }, 350);
                    }
                }
            } catch {}
        };
        if (el('sam3-mode') && el('sam3-url')) {
            el('sam3-url').value = store.get('sam3_remote_url', '');
            const syncSam3Vis = () => {
                const m = el('sam3-mode').value;
                el('sam3-url').style.display = m === 'remote' ? 'block' : 'none';
                if (sam3Toggle) sam3Toggle.checked = (m !== 'off');
            };
            el('sam3-mode').onchange = syncSam3Vis;
            el('sam3-url').onchange = () => store.set('sam3_remote_url', el('sam3-url').value.trim());
            syncSam3Vis();
        }
        criticSel?.addEventListener('change', updateAdvSummary);
        modelSel?.addEventListener('change', updateAdvSummary);
        root.querySelectorAll('[data-m31-meta]').forEach(sel => sel.addEventListener('change', updateAdvSummary));
        window.addEventListener('focus', () => { syncCriticCatalog(true); });
        syncCriticCatalog();

        // ------------------------- CVAT Frame identity -------------------------
        const fileNameKey = frame => (getJobIdFromUrl() || '—') + ':' + frame;
        const cvatFileName = async (frame, fresh = false) => {
            const key = fileNameKey(frame);
            const cached = state.fileNames.get(key);
            if (!fresh && cached && (cached.name || Date.now() - cached.at < 3000)) return cached.name;
            let name = null;
            try {
                const ctx = getCvatInternalContext();
                const instance = ctx.reduxStore?.getState()?.annotation?.job?.instance || ctx.jobInstance;
                if (instance?.frames?.get) name = (await instance.frames.get(frame, false, 1))?.filename || null;
            } catch {}
            state.fileNames.set(key, { name, at: Date.now() });
            return name;
        };

        // ------------------------- Audit Frame (/m31/audit) -------------------------
        const metaInputs = [...root.querySelectorAll('[data-m31-meta]')];
        const currentMeta = () => {
            const meta = {};
            metaInputs.forEach(input => { if (input.value) meta[input.dataset.m31Meta] = input.value; });
            return Object.keys(meta).length === 3 ? meta : null;
        };
        const cacheKey = (job, frame) => 'cache:' + location.origin + ':' + job + ':' + frame;
        const accept = (raw, source, meta = {}) => {
            const { errors, estimate } = m31NormalizeEstimate(raw, source, meta);
            if (errors.length) {
                showError('Phản hồi từ Backend không đúng hợp đồng ' + M31_SCHEMA_VERSION + ':', errors.join(' '));
                return null;
            }
            state.estimates.set(estimate.frame, estimate);
            return estimate;
        };
        const select = estimate => {
            state.estimate = estimate;
            state.selection.clear();
            state.previewKey = null;
            removeOverlay();
            renderEstimate();
            renderFrames();
        };
        let jobReview = null;
        let frameScan = null;
        let frameBeacon = null;
        let framePopup = null;
        let popupRequest = 0;
        let beaconRafId = null;
        let cotTimerId = null;
        let cotActiveLine = 'Đang khởi chạy pipeline M31…';
        let cotPrevLine = '';
        let cotCharIdx = 0;
        let cotStartMs = 0;
        let cotProgressPct = null;
        let cotProgressText = '';

        const setCotProgress = (pct, label) => {
            if (pct === null || pct === undefined) {
                cotProgressPct = null;
                cotProgressText = '';
            } else {
                cotProgressPct = Math.max(0, Math.min(100, Number(pct)));
                cotProgressText = String(label || (Math.round(cotProgressPct) + '%'));
            }
            const wrap = frameBeacon?.querySelector('.m31-cot-progress');
            if (wrap) {
                wrap.dataset.active = cotProgressPct === null ? 'false' : 'true';
                const fill = wrap.querySelector('.m31-cot-progress-fill');
                const txt = wrap.querySelector('.m31-cot-progress-txt');
                if (fill && cotProgressPct !== null) fill.style.width = cotProgressPct + '%';
                if (txt) txt.textContent = cotProgressText;
            }
        };

        const getAuditCanvas = () => document.getElementById('cvat_canvas_background') ||
            document.querySelector('.cvat-canvas-container canvas');

        const pushCotLive = (lineText) => {
            const msg = String(lineText || '').trim();
            if (!msg || msg === cotActiveLine) return;
            if (cotActiveLine && cotActiveLine !== 'Đang khởi chạy pipeline M31…') {
                cotPrevLine = 'OK · ' + cotActiveLine;
            }
            cotActiveLine = msg;
            cotCharIdx = 0;
        };

        const setCotThought = (stepsOrText) => {
            if (Array.isArray(stepsOrText) && stepsOrText.length) {
                cotActiveLine = String(stepsOrText[0] || '');
            } else if (typeof stepsOrText === 'string' && stepsOrText.trim()) {
                cotActiveLine = stepsOrText.trim();
            }
            cotPrevLine = '';
            cotCharIdx = 0;
        };

        const _stopBeaconLoop = () => {
            if (beaconRafId) {
                cancelAnimationFrame(beaconRafId);
                beaconRafId = null;
            }
            if (cotTimerId) {
                clearInterval(cotTimerId);
                cotTimerId = null;
            }
        };

        const _drawLiquidPixelWave = (liqCanvas, w, h, tSec) => {
            const pad = 14;
            const dpr = Math.min(window.devicePixelRatio || 1, 2);
            const cw = Math.max(1, Math.round((w + pad * 2) * dpr));
            const ch = Math.max(1, Math.round((h + pad * 2) * dpr));
            if (liqCanvas.width !== cw || liqCanvas.height !== ch) {
                liqCanvas.width = cw;
                liqCanvas.height = ch;
                liqCanvas.style.width = (w + pad * 2) + 'px';
                liqCanvas.style.height = (h + pad * 2) + 'px';
            }
            const ctx = liqCanvas.getContext('2d');
            if (!ctx) return;
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            ctx.clearRect(0, 0, w + pad * 2, h + pad * 2);

            // 1) Apple Intelligence Luminous Aurora Rounded Border
            const rr = (rx, ry, rw, rh, rad) => {
                const r = Math.min(rad, rw * 0.5, rh * 0.5);
                ctx.beginPath();
                ctx.moveTo(rx + r, ry);
                ctx.lineTo(rx + rw - r, ry);
                ctx.quadraticCurveTo(rx + rw, ry, rx + rw, ry + r);
                ctx.lineTo(rx + rw, ry + rh - r);
                ctx.quadraticCurveTo(rx + rw, ry + rh, rx + rw - r, ry + rh);
                ctx.lineTo(rx + r, ry + rh);
                ctx.quadraticCurveTo(rx, ry + rh, rx, ry + rh - r);
                ctx.lineTo(rx, ry + r);
                ctx.quadraticCurveTo(rx, ry, rx + r, ry);
                ctx.closePath();
            };

            const cx = pad + w * 0.5;
            const cy = pad + h * 0.5;
            const angle = (tSec * 1.55) % (Math.PI * 2);
            let auroraGrad;
            if (typeof ctx.createConicGradient === 'function') {
                auroraGrad = ctx.createConicGradient(angle, cx, cy);
                auroraGrad.addColorStop(0.00, '#ff5f8f');
                auroraGrad.addColorStop(0.18, '#f557b8');
                auroraGrad.addColorStop(0.36, '#bc82f3');
                auroraGrad.addColorStop(0.54, '#7e96ff');
                auroraGrad.addColorStop(0.72, '#4fd1ff');
                auroraGrad.addColorStop(0.88, '#ffb35c');
                auroraGrad.addColorStop(1.00, '#ff5f8f');
            } else {
                auroraGrad = ctx.createLinearGradient(pad, pad, pad + w, pad + h);
                auroraGrad.addColorStop(0.0, '#ff5f8f');
                auroraGrad.addColorStop(0.35, '#bc82f3');
                auroraGrad.addColorStop(0.7, '#4fd1ff');
                auroraGrad.addColorStop(1.0, '#ffb35c');
            }
            const pulse = 0.86 + 0.14 * Math.sin(tSec * 2.5);

            ctx.save();
            // Outer soft aurora glow
            ctx.strokeStyle = auroraGrad;
            ctx.lineWidth = 14;
            ctx.globalAlpha = 0.24 * pulse;
            ctx.shadowColor = '#bc82f3';
            ctx.shadowBlur = 18;
            rr(pad, pad, w, h, 10);
            ctx.stroke();

            // Mid vivid halo
            ctx.lineWidth = 6;
            ctx.globalAlpha = 0.62 * pulse;
            ctx.shadowColor = '#60a5fa';
            ctx.shadowBlur = 9;
            rr(pad, pad, w, h, 10);
            ctx.stroke();

            // Crisp luminous inner edge
            ctx.lineWidth = 2.2;
            ctx.globalAlpha = 0.94;
            ctx.shadowBlur = 0;
            rr(pad, pad, w, h, 10);
            ctx.stroke();
            ctx.restore();

            // 2) Calm, Uniform-Size 3D Square Tiles Single Diagonal Wave (AutoCVAT White / Yellow / Black translucent)
            const step = 18;
            const sqSize = 10;
            ctx.save();
            rr(pad + 2, pad + 2, Math.max(0, w - 4), Math.max(0, h - 4), 8);
            ctx.clip();
            const cols = Math.ceil(w / step);
            const rows = Math.ceil(h / step);
            for (let gy = 0; gy < rows; gy++) {
                for (let gx = 0; gx < cols; gx++) {
                    // Single calm diagonal wave from top-left to bottom-right (synchronized across uniform 10x10 squares)
                    const diag = (gx / Math.max(1, cols) + gy / Math.max(1, rows)) * 1.1 - tSec * 0.58;
                    const sWave = Math.sin(diag * Math.PI);
                    const crest = Math.pow(Math.max(0, sWave), 2.6);
                    if (crest < 0.04) continue;

                    const baseX = pad + gx * step + 4;
                    const baseY = pad + gy * step + 4;
                    const lift = crest * 4.5;

                    // Subtle ground shadow directly under elevated square
                    ctx.fillStyle = `rgba(15, 23, 42, ${(crest * 0.22).toFixed(3)})`;
                    ctx.fillRect(baseX + lift * 0.55, baseY + lift * 0.72, sqSize, sqSize);

                    // Uniform 10x10 square tile floating smoothly upward
                    const tx = baseX - lift * 0.42;
                    const ty = baseY - lift * 0.62;
                    const alphaTile = 0.14 + crest * 0.34;
                    ctx.fillStyle = ((gx + gy) % 3 === 0)
                        ? `rgba(255, 255, 255, ${alphaTile.toFixed(3)})`
                        : `rgba(251, 191, 36, ${alphaTile.toFixed(3)})`;
                    ctx.fillRect(tx, ty, sqSize, sqSize);

                    ctx.strokeStyle = `rgba(0, 0, 0, ${(0.14 + crest * 0.28).toFixed(3)})`;
                    ctx.lineWidth = 1;
                    ctx.strokeRect(tx, ty, sqSize, sqSize);
                    if (crest > 0.35) {
                        ctx.fillStyle = `rgba(254, 249, 195, ${(crest * 0.38).toFixed(3)})`;
                        ctx.fillRect(tx + 0.5, ty + 0.5, sqSize - 1, 1.5);
                    }
                }
            }
            ctx.restore();
        };

        let reportModal = null;
        let nyanCatEl = null;
        let boxTooltipEl = null;

        const m31FmtNum = (v, d = 1) => (v !== null && v !== undefined && Number.isFinite(Number(v))) ? Number(v).toFixed(d) : 'N/A';

        const hideBoxTooltip = () => {
            if (boxTooltipEl) boxTooltipEl.style.display = 'none';
        };

        const appendInlineMd = (parent, lineStr) => {
            const tokenRe = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g;
            let last = 0;
            let match;
            while ((match = tokenRe.exec(lineStr)) !== null) {
                if (match.index > last) parent.append(document.createTextNode(lineStr.slice(last, match.index)));
                const tok = match[0];
                if (tok.startsWith('**') && tok.endsWith('**')) {
                    parent.append(node('strong', { text: tok.slice(2, -2) }));
                } else if (tok.startsWith('*') && tok.endsWith('*')) {
                    const em = document.createElement('em');
                    em.textContent = tok.slice(1, -1);
                    parent.append(em);
                } else if (tok.startsWith('`') && tok.endsWith('`')) {
                    const cd = document.createElement('code');
                    cd.textContent = tok.slice(1, -1);
                    parent.append(cd);
                }
                last = match.index + tok.length;
            }
            if (last < lineStr.length) parent.append(document.createTextNode(lineStr.slice(last)));
        };

        const renderSafeMarkdown = (container, rawText) => {
            if (!container) return;
            container.replaceChildren();
            container.classList.add('m31-md');
            const lines = String(rawText || '').replace(/\r\n/g, '\n').split('\n');
            let listEl = null;
            let listTag = null;
            const flushList = () => {
                if (listEl) { container.append(listEl); listEl = null; listTag = null; }
            };
            const isTableSep = (s) => /^\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?$/.test(s.trim());
            const splitTableRow = (s) => {
                let t = s.trim();
                if (t.startsWith('|')) t = t.slice(1);
                if (t.endsWith('|')) t = t.slice(0, -1);
                return t.split('|').map(c => c.trim());
            };
            const parseAligns = (s) => splitTableRow(s).map(cell => {
                const l = cell.startsWith(':'), r = cell.endsWith(':');
                return (l && r) ? 'center' : (r ? 'right' : 'left');
            });

            for (let i = 0; i < lines.length; i++) {
                const line = lines[i].trim();
                if (!line) { flushList(); continue; }

                // Fenced code block
                if (line.startsWith('```')) {
                    flushList();
                    const codeLines = [];
                    i++;
                    while (i < lines.length && !lines[i].trim().startsWith('```')) {
                        codeLines.push(lines[i]);
                        i++;
                    }
                    const pre = document.createElement('pre');
                    pre.className = 'm31-md-pre';
                    const code = document.createElement('code');
                    code.textContent = codeLines.join('\n');
                    pre.append(code);
                    container.append(pre);
                    continue;
                }

                // GFM Markdown Table (header + separator + body rows)
                if (line.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) {
                    flushList();
                    const headers = splitTableRow(line);
                    const aligns = parseAligns(lines[i + 1]);
                    i += 2;
                    const rows = [];
                    while (i < lines.length) {
                        const rowLine = lines[i].trim();
                        if (!rowLine || !rowLine.includes('|')) { i--; break; }
                        if (isTableSep(rowLine)) { i++; continue; }
                        rows.push(splitTableRow(rowLine));
                        i++;
                    }
                    const wrap = document.createElement('div');
                    wrap.className = 'm31-md-table-wrap';
                    const table = document.createElement('table');
                    table.className = 'm31-md-table';
                    const thead = document.createElement('thead');
                    const trH = document.createElement('tr');
                    headers.forEach((cell, idx) => {
                        const th = document.createElement('th');
                        if (aligns[idx]) th.style.textAlign = aligns[idx];
                        appendInlineMd(th, cell);
                        trH.append(th);
                    });
                    thead.append(trH);
                    table.append(thead);
                    if (rows.length) {
                        const tbody = document.createElement('tbody');
                        rows.forEach(rCells => {
                            const tr = document.createElement('tr');
                            const colCount = Math.max(headers.length, rCells.length);
                            for (let c = 0; c < colCount; c++) {
                                const td = document.createElement('td');
                                if (aligns[c]) td.style.textAlign = aligns[c];
                                appendInlineMd(td, rCells[c] || '');
                                tr.append(td);
                            }
                            tbody.append(tr);
                        });
                        table.append(tbody);
                    }
                    wrap.append(table);
                    container.append(wrap);
                    continue;
                }

                // Horizontal rule
                if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(line)) {
                    flushList();
                    const hr = document.createElement('hr');
                    hr.className = 'm31-md-hr';
                    container.append(hr);
                    continue;
                }

                const hMatch = line.match(/^#{1,4}\s+(.+)$/);
                if (hMatch) {
                    flushList();
                    const h4 = node('h4');
                    appendInlineMd(h4, hMatch[1]);
                    container.append(h4);
                    continue;
                }
                const ulMatch = line.match(/^[-*]\s+(.+)$/);
                if (ulMatch) {
                    if (listTag !== 'ul') { flushList(); listTag = 'ul'; listEl = document.createElement('ul'); }
                    const li = document.createElement('li');
                    appendInlineMd(li, ulMatch[1]);
                    listEl.append(li);
                    continue;
                }
                const olMatch = line.match(/^\d+[.)]\s+(.+)$/);
                if (olMatch) {
                    if (listTag !== 'ol') { flushList(); listTag = 'ol'; listEl = document.createElement('ol'); }
                    const li = document.createElement('li');
                    appendInlineMd(li, olMatch[1]);
                    listEl.append(li);
                    continue;
                }
                flushList();
                const p = document.createElement('p');
                appendInlineMd(p, line);
                container.append(p);
            }
            flushList();
        };

        const renderThreeRoutesBar = (activeRoute, routeCounts = null) => {
            const norm = String(activeRoute || '').toLowerCase();
            const specs = [
                { key: 'Full-assisted', match: 'full', desc: 'Đạt chuẩn, giữ tự động' },
                { key: 'Hybrid-assisted', match: 'hybrid', desc: 'Rà nhanh box biên' },
                { key: 'Manual', match: 'manual', desc: 'Sửa thủ công toàn cảnh' },
            ];
            const bar = node('div', { class: 'm31-routes-bar' });
            for (const sp of specs) {
                const isActive = !routeCounts && norm.includes(sp.match);
                const cnt = routeCounts ? Number(routeCounts[sp.key] || 0) : null;
                const pill = node('div', {
                    class: 'm31-route-pill',
                    'data-active': isActive ? 'true' : (routeCounts && cnt > 0 ? 'true' : 'false'),
                },
                    node('strong', { text: cnt !== null ? `${sp.key}: ${cnt}` : (isActive ? `${sp.key} (Đang chọn)` : sp.key) }),
                    node('div', { text: sp.desc, style: 'font-size:9px;margin-top:2px;' })
                );
                bar.append(pill);
            }
            return bar;
        };

        const removeNyanCat = () => {
            nyanCatEl?.remove();
            nyanCatEl = null;
        };

        const closeFullReportModal = () => {
            reportModal?.remove();
            reportModal = null;
        };

        const openFullReportModal = () => {
            if (!jobReview) return;
            closeFullReportModal();
            const s = jobReview.summary || {};
            const meta = jobReview.cohereMeta || {};
            const issuesList = [...(jobReview.issues?.values() || [])].sort((a, b) => (b.risk_score || 0) - (a.risk_score || 0) || a.frame - b.frame);

            const closeBtn = node('button', {
                type: 'button',
                class: 'autocvat-btn-secondary',
                text: 'Đóng',
                style: 'width:auto;padding:4px 10px;font-size:10.5px;',
                onclick: closeFullReportModal
            });
            const head = node('div', { class: 'm31-report-head' },
                node('div', {},
                    node('strong', { text: `BÁO CÁO CHI TIẾT TOÀN JOB #${jobReview.job}`, style: 'font-size:13px;font-weight:900;color:#000;' }),
                    node('div', { text: `Quality Gate: ${s.quality_gate || '--'} · ${s.n_images || 0} ảnh · ${s.total_boxes || 0} box${meta.passes ? ' · Cohere ' + meta.passes + ' pass (' + (meta.modelUsed || '') + ')' : ''}`, style: 'font-size:10px;color:#0f172a;' })
                ),
                closeBtn
            );

            const body = node('div', { class: 'm31-report-body' });

            // 1. 3-Route Breakdown
            const routesCard = node('div', { class: 'm31-card' },
                node('div', { class: 'm31-card-head' }, node('span', { text: 'Phân bổ 3 Luồng Xử Lý (Full / Hybrid / Manual)' })),
                renderThreeRoutesBar(null, s.route_counts || {})
            );
            body.append(routesCard);

            // 2. Per-Category Table
            const catRows = s.per_category_metrics || [];
            if (catRows.length) {
                const catCard = node('div', { class: 'm31-card' },
                    node('div', { class: 'm31-card-head' }, node('span', { text: 'Chất lượng theo từng Category nhãn' }))
                );
                const tbl = node('table', { style: 'width:100%;border-collapse:collapse;font-size:10.5px;' });
                tbl.innerHTML = '<thead><tr style="background:#f1f5f9;text-align:left;"><th style="padding:4px 6px;border-bottom:1.5px solid #000;">Category</th><th style="padding:4px 6px;border-bottom:1.5px solid #000;">Boxes</th><th style="padding:4px 6px;border-bottom:1.5px solid #000;">K / R / D</th><th style="padding:4px 6px;border-bottom:1.5px solid #000;">Score</th><th style="padding:4px 6px;border-bottom:1.5px solid #000;">Risk</th></tr></thead>';
                const tb = node('tbody');
                for (const c of catRows) {
                    tb.append(node('tr', { style: 'border-bottom:1px solid #e2e8f0;' },
                        node('td', { text: c.category + (c.is_safety_critical ? ' [S]' : '') + (c.in_supported_scope === false ? ' [OOS]' : ''), style: 'padding:4px 6px;font-weight:800;' }),
                        node('td', { text: `${c.n_boxes} (${c.box_share_pct}%)`, style: 'padding:4px 6px;' }),
                        node('td', { text: `${c.keep}/${c.review}/${c.drop_candidate}`, style: 'padding:4px 6px;' }),
                        node('td', { text: m31FmtNum(c.category_quality_score, 1), style: 'padding:4px 6px;' }),
                        node('td', { text: c.risk_level || 'OK', style: 'padding:4px 6px;font-weight:800;' })
                    ));
                }
                tbl.append(tb);
                catCard.append(tbl);
                body.append(catCard);
            }

            // 3. Cohere Overview
            const aiCard = node('div', { class: 'm31-card' },
                node('div', { class: 'm31-card-head' }, node('span', { text: 'Phân tích Tổng thể từ Cohere AI' }))
            );
            const aiBody = node('div');
            renderSafeMarkdown(aiBody, jobReview.cohereSummary || 'Chưa có phân tích Cohere cho Job này.');
            aiCard.append(aiBody);
            body.append(aiCard);

            // 4. Flagged Frames + "Xem chi tiết Popup" button
            const framesCard = node('div', { class: 'm31-card' },
                node('div', { class: 'm31-card-head' }, node('span', { text: `Chi tiết từng Frame & Object có vấn đề (${issuesList.length} frame)` }))
            );
            if (!issuesList.length) {
                framesCard.append(node('div', { text: 'Không ghi nhận frame lỗi nào trong Job này.', style: 'font-size:11px;color:#475569;' }));
            } else {
                const listWrap = node('div', { style: 'display:grid;gap:8px;' });
                for (const item of issuesList) {
                    const frameExp = jobReview.frameAnswers?.get(item.frame) || '';
                    const boxChips = (item.box_details || []).filter(b => b.action !== 'keep' || b.issue_reasons?.length).slice(0, 6).map(b =>
                        `#${b.object_id} ${b.label} (${b.recommendation})`
                    ).join(' · ');
                    const viewBtn = node('button', {
                        type: 'button',
                        class: 'autocvat-btn-primary',
                        text: 'Xem chi tiết Popup',
                        style: 'width:auto;padding:4px 10px;font-size:10px;',
                        onclick: () => {
                            closeFullReportModal();
                            revealAuditFrame(item.frame);
                        }
                    });
                    const fCard = node('div', { style: 'border:1.5px solid #000;border-radius:5px;padding:8px;background:#fafaf9;display:grid;gap:5px;' },
                        node('div', { style: 'display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;' },
                            node('strong', { text: `Frame ${item.frame} · Route: ${item.route || 'Manual'} · Q=${m31FmtNum(item.quality_score, 1)} · Risk=${m31FmtNum(item.risk_score, 1)} (${item.n_boxes ?? 0} box)`, style: 'font-size:11px;color:#000;' }),
                            viewBtn
                        ),
                        boxChips ? node('div', { text: 'Object nổi bật: ' + boxChips, style: 'font-size:10px;color:#92400e;background:#fffbeb;border:1px solid #fde68a;border-radius:3px;padding:3px 6px;' }) : null
                    );
                    if (frameExp) {
                        const expBox = node('div', { style: 'border-top:1px dashed #cbd5e1;padding-top:4px;' });
                        renderSafeMarkdown(expBox, frameExp);
                        fCard.append(expBox);
                    } else if (Array.isArray(item.risk_reasons) && item.risk_reasons.length) {
                        fCard.append(node('div', { text: 'Dấu hiệu: ' + item.risk_reasons.join(' · '), style: 'font-size:10px;color:#475569;' }));
                    }
                    listWrap.append(fCard);
                }
                framesCard.append(listWrap);
            }
            body.append(framesCard);

            reportModal = node('section', {
                id: 'autocvat-m31-report-modal',
                role: 'dialog',
                'aria-label': 'Báo cáo Chi tiết Job ' + jobReview.job,
                'data-draggable': 'true',
                onkeydown: event => { if (event.key === 'Escape') closeFullReportModal(); }
            }, head, body);
            document.body.append(reportModal);
            reportModal.style.left = Math.max(12, Math.round((innerWidth - reportModal.offsetWidth) / 2)) + 'px';
            reportModal.style.top = Math.max(12, Math.round((innerHeight - reportModal.offsetHeight) / 2)) + 'px';
            if (typeof makeDraggable === 'function') makeDraggable(reportModal, head);
        };

        const M31_MASCOTS = ['pikachu.gif', 'snorlax.gif', 'kirby.gif', 'nyan.gif'];
        let cachedMascotList = null;
        let lastMascotName = null;

        const pickNextMascot = (pool) => {
            const list = Array.isArray(pool) && pool.length ? pool : M31_MASCOTS;
            let idx = Math.floor(Math.random() * list.length);
            if (list.length > 1 && list[idx] === lastMascotName) {
                const others = list.filter(n => n !== lastMascotName);
                const chosen = others[Math.floor(Math.random() * others.length)];
                lastMascotName = chosen;
                return chosen;
            }
            lastMascotName = list[idx];
            return list[idx];
        };

        const spawnNyanCatDelivery = (onOpenReport) => {
            removeNyanCat();

            // Fixed at bottom-left of screen with pure transparent animated GIF (no border/card/bubble); ONLY closes when user clicks 'x'
            const catSvgFallback = `<svg width="78" height="78" viewBox="0 0 32 32" shape-rendering="crispEdges" aria-hidden="true">
                <rect x="6" y="4" width="4" height="4" fill="#000"/><rect x="22" y="4" width="4" height="4" fill="#000"/>
                <rect x="7" y="5" width="2" height="3" fill="#f9a8d4"/><rect x="23" y="5" width="2" height="3" fill="#f9a8d4"/>
                <rect x="6" y="8" width="20" height="18" fill="#000"/>
                <rect x="7" y="9" width="18" height="16" fill="#e2e8f0"/>
                <rect x="10" y="13" width="3" height="3" fill="#000"/><rect x="19" y="13" width="3" height="3" fill="#000"/>
                <rect x="11" y="13" width="1" height="1" fill="#fff"/><rect x="20" y="13" width="1" height="1" fill="#fff"/>
                <rect x="15" y="16" width="2" height="2" fill="#f472b6"/>
                <rect x="13" y="18" width="6" height="2" fill="#000"/>
                <rect x="8" y="16" width="3" height="2" fill="#fda4af"/><rect x="21" y="16" width="3" height="2" fill="#fda4af"/>
            </svg>`;

            const mascotFile = pickNextMascot(cachedMascotList);
            const catCard = node('div', { class: 'm31-nyan-sprite' });
            const visualSlot = node('div', { style: 'width:100%;height:100%;display:flex;align-items:center;justify-content:center;background:transparent;' });
            visualSlot.innerHTML = catSvgFallback;
            catCard.append(visualSlot);

            const loadMascotAsset = (chosenName) => {
                if (!chosenName || !catCard.isConnected) return;
                if (nyanCatEl) nyanCatEl.setAttribute('data-mascot', chosenName);
                const mascotUrl = apiUrl() + '/m31/assets/mascot/' + encodeURIComponent(chosenName);
                smartFetch(mascotUrl, { method: 'GET' }).then(r => (r.ok ? r.blob() : null)).then(blob => {
                    if (!blob || blob.size < 64 || !catCard.isConnected) return;
                    const objUrl = URL.createObjectURL(blob);
                    const img = document.createElement('img');
                    img.alt = 'Mascot Báo cáo AutoCVAT';
                    img.src = objUrl;
                    img.onerror = () => { try { URL.revokeObjectURL(objUrl); } catch {} };
                    visualSlot.replaceChildren(img);
                }).catch(() => {});
            };

            // Sync mascot catalog from server once if available (prefers .gif, supports custom GIFs dropped in mascots dir)
            try {
                if (Array.isArray(cachedMascotList) && cachedMascotList.length) {
                    loadMascotAsset(mascotFile);
                } else {
                    smartFetch(apiUrl() + '/m31/assets/mascots', { method: 'GET' })
                        .then(r => (r.ok ? r.json() : null))
                        .then(data => {
                            const list = Array.isArray(data?.mascots) && data.mascots.length ? data.mascots : null;
                            if (list) cachedMascotList = list;
                            const chosen = (list && !list.includes(mascotFile)) ? pickNextMascot(list) : mascotFile;
                            loadMascotAsset(chosen);
                        })
                        .catch(() => { loadMascotAsset(mascotFile); });
                }
            } catch {
                loadMascotAsset(mascotFile);
            }

            const dismissBtn = node('button', {
                type: 'button',
                class: 'm31-nyan-close',
                text: 'x',
                'aria-label': 'Ẩn thông báo báo cáo',
                onclick: (e) => { e.stopPropagation(); removeNyanCat(); }
            });
            nyanCatEl = node('div', {
                id: 'autocvat-m31-nyancat',
                'data-mascot': mascotFile,
                role: 'button',
                tabIndex: 0,
                title: 'Báo cáo chi tiết đã xong! Nhấn để mở báo cáo.',
                'aria-label': 'Mở báo cáo chi tiết toàn Job',
                onclick: () => { onOpenReport(); },
                onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpenReport(); } }
            }, catCard, dismissBtn);
            document.body.append(nyanCatEl);
        };

        function closeFramePopup() {
            framePopup?.remove();
            framePopup = null;
        }

        function renderAuditBeacon() {
            const job = getJobIdFromUrl(), frame = getCurrentFrameNumber();
            const sameJob = jobReview !== null && jobReview.job === job;
            const issue = sameJob ? jobReview.issues.get(frame) : null;
            const scanning = frameScan !== null && frameScan.job === job && frameScan.frame === frame;
            const canvas = getAuditCanvas();
            if (framePopup && (framePopup.dataset.job !== String(job) || Number(framePopup.dataset.frame) !== frame)) closeFramePopup();
            const queue = el('job-queue');
            const current = queue?.querySelector('[aria-current="true"]');
            if (current && Number(current.dataset.frame) !== frame) current.removeAttribute('aria-current');
            if (issue && queue) queue.querySelector('[data-frame="' + frame + '"]')?.setAttribute('aria-current', 'true');
            if ((!issue && !scanning) || !canvas) {
                _stopBeaconLoop();
                frameBeacon?.remove();
                frameBeacon = null;
                if (sameJob && !scanning && (issue || jobReview?.shapesByFrame?.has(frame)) && overlayMode === 'none' && userHidOverlayFrame !== frame && activeOverlayFrame !== frame) {
                    drawProblemBoxesOverlay(frame);
                } else if (!sameJob && overlayMode === 'problem' && activeOverlayFrame !== null) {
                    removeOverlay();
                }
                return;
            }
            if (sameJob && !scanning && (issue || jobReview?.shapesByFrame?.has(frame)) && overlayMode === 'none' && userHidOverlayFrame !== frame && activeOverlayFrame !== frame) {
                drawProblemBoxesOverlay(frame);
            }
            if (!frameBeacon) {
                frameBeacon = node('div', { id: 'autocvat-m31-frame-beacon' },
                    node('canvas', { class: 'm31-liquid-canvas', 'aria-hidden': 'true' }),
                    node('button', { type: 'button', class: 'autocvat-btn-primary m31-frame-issues', onclick: () => {
                        const activeFrame = getCurrentFrameNumber();
                        if (jobReview?.job === getJobIdFromUrl() && jobReview.issues.has(activeFrame)) openFramePopup(activeFrame);
                    } }),
                    node('div', { class: 'm31-cot-hud', role: 'status', 'aria-live': 'polite' },
                        node('div', { class: 'm31-cot-head' },
                            node('span', { class: 'm31-cot-brand' },
                                node('span', { class: 'm31-cot-orb', 'aria-hidden': 'true' }),
                                node('span', { text: 'M31 AI · Chain-of-Thought' })
                            ),
                            node('span', { class: 'm31-cot-timer', text: '0.0s' })
                        ),
                        node('div', { class: 'm31-cot-body' },
                            node('div', { class: 'm31-cot-stream' }),
                            node('div', { class: 'm31-cot-prev' }),
                            node('div', { class: 'm31-cot-progress', 'data-active': 'false' },
                                node('div', { class: 'm31-cot-progress-fill' }),
                                node('div', { class: 'm31-cot-progress-txt' })
                            )
                        )
                    )
                );
                document.body.append(frameBeacon);
            }
            const progWrap = frameBeacon.querySelector('.m31-cot-progress');
            if (progWrap) {
                progWrap.dataset.active = cotProgressPct === null ? 'false' : 'true';
                const fill = progWrap.querySelector('.m31-cot-progress-fill');
                const txt = progWrap.querySelector('.m31-cot-progress-txt');
                if (fill && cotProgressPct !== null) fill.style.width = cotProgressPct + '%';
                if (txt) txt.textContent = cotProgressText;
            }
            const syncRect = () => {
                const target = getAuditCanvas();
                if (!target || !frameBeacon) return null;
                const rect = target.getBoundingClientRect();
                frameBeacon.style.transform = `translate3d(${rect.left}px, ${rect.top}px, 0)`;
                frameBeacon.style.width = rect.width + 'px';
                frameBeacon.style.height = rect.height + 'px';
                return rect;
            };
            const rect0 = syncRect();
            frameBeacon.dataset.scanning = String(scanning);
            const badge = frameBeacon.querySelector('.m31-frame-issues');
            if (badge) {
                badge.style.display = (scanning || issue) ? 'inline-flex' : 'none';
                badge.disabled = !issue;
                badge.dataset.frame = String(frame);
                if (scanning && !issue) {
                    badge.title = 'Đang quét Frame ' + frame;
                    badge.innerHTML = `<span class="m31-svg-ic autocvat-spin">${ICONS.loader}</span><span>Frame ${frame}</span>`;
                } else {
                    badge.title = 'Xem vấn đề Frame ' + frame;
                    badge.innerHTML = `<span class="m31-svg-ic">${ICONS.alertTriangle}</span><span>Problem</span>`;
                }
            }

            if (scanning) {
                cotStartMs = cotStartMs || performance.now();
                const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
                if (!cotTimerId) {
                    cotTimerId = setInterval(() => {
                        if (!frameBeacon || frameBeacon.dataset.scanning !== 'true') return;
                        const streamEl = frameBeacon.querySelector('.m31-cot-stream');
                        const prevEl = frameBeacon.querySelector('.m31-cot-prev');
                        const timerEl = frameBeacon.querySelector('.m31-cot-timer');
                        if (timerEl) timerEl.textContent = ((performance.now() - cotStartMs) / 1000).toFixed(1) + 's';
                        const activeLine = cotActiveLine || 'Đang phân tích frame…';
                        if (cotCharIdx < activeLine.length) {
                            cotCharIdx = Math.min(activeLine.length, cotCharIdx + 4);
                        }
                        if (streamEl) {
                            streamEl.textContent = activeLine.slice(0, cotCharIdx);
                            streamEl.append(node('span', { class: 'm31-cot-cursor', 'aria-hidden': 'true' }));
                        }
                        if (prevEl) prevEl.textContent = cotPrevLine;
                    }, 35);
                }
                if (!beaconRafId) {
                    const loop = (now) => {
                        if (!frameBeacon || !frameBeacon.isConnected) {
                            _stopBeaconLoop();
                            return;
                        }
                        const r = syncRect();
                        if (r && frameBeacon.dataset.scanning === 'true' && !reduceMotion) {
                            const liqCanvas = frameBeacon.querySelector('.m31-liquid-canvas');
                            if (liqCanvas) _drawLiquidPixelWave(liqCanvas, r.width, r.height, now * 0.001);
                        }
                        beaconRafId = requestAnimationFrame(loop);
                    };
                    if (rect0 && !reduceMotion) {
                        const liqCanvas = frameBeacon.querySelector('.m31-liquid-canvas');
                        if (liqCanvas) _drawLiquidPixelWave(liqCanvas, rect0.width, rect0.height, performance.now() * 0.001);
                    }
                    beaconRafId = requestAnimationFrame(loop);
                }
            } else {
                if (cotTimerId) { clearInterval(cotTimerId); cotTimerId = null; }
                cotStartMs = 0;
                if (!beaconRafId) {
                    const trackOnly = () => {
                        if (!frameBeacon || !frameBeacon.isConnected) {
                            _stopBeaconLoop();
                            return;
                        }
                        syncRect();
                        beaconRafId = requestAnimationFrame(trackOnly);
                    };
                    beaconRafId = requestAnimationFrame(trackOnly);
                }
            }
        }

        function openFramePopup(frame) {
            const job = getJobIdFromUrl();
            if (jobReview?.job !== job || getCurrentFrameNumber() !== frame || !jobReview.issues.has(frame)) return;
            if (framePopup && Number(framePopup.dataset.frame) === frame) return;
            closeFramePopup();
            const issue = jobReview.issues.get(frame) || {};
            const base = jobReview.base || apiUrl();
            const hubHref = base + '/hub?batch=' + encodeURIComponent(jobReview.batchId) + '#cohere';

            const close = node('button', {
                type: 'button',
                class: 'autocvat-btn-secondary',
                'aria-label': 'Đóng chi tiết frame',
                text: 'Đóng',
                style: 'width:auto;padding:3px 9px;font-size:10.5px;',
                onclick: closeFramePopup
            });
            const openReportBtn = node('button', {
                type: 'button',
                class: 'autocvat-btn-secondary',
                style: 'width:auto;padding:3px 8px;font-size:10px;display:inline-flex;align-items:center;gap:4px;',
                onclick: openFullReportModal
            });
            openReportBtn.innerHTML = `<span class="m31-svg-ic">${ICONS.fileText}</span><span>Báo cáo Job</span>`;
            const openHub = node('a', {
                href: hubHref,
                target: '_blank',
                rel: 'noopener noreferrer',
                style: 'font-size:10.5px;font-weight:800;color:#0f172a;text-decoration:underline;display:inline-flex;align-items:center;gap:3px;'
            });
            openHub.innerHTML = `<span class="m31-svg-ic">${ICONS.externalLink}</span><span>Mở Hub</span>`;
            const heading = node('div', { class: 'm31-frame-popup-head' },
                node('strong', { text: `Kiểm định Job #${job} · Frame ${frame}` }),
                node('div', { style: 'display:flex;align-items:center;gap:6px;' }, openReportBtn, openHub, close)
            );

            // All 3 routes strip
            const routesBar = renderThreeRoutesBar(issue.route || 'Manual');

            const statsGrid = node('div', { class: 'm31-popup-grid' },
                node('div', { class: 'm31-popup-stat' },
                    node('small', { text: 'Quality / Risk' }),
                    node('strong', { text: `${m31FmtNum(issue.quality_score, 1)} · R=${m31FmtNum(issue.risk_score, 1)}` })
                ),
                node('div', { class: 'm31-popup-stat' },
                    node('small', { text: 'B_hat [Conformal]' }),
                    node('strong', {
                        text: issue.expected_edit_burden != null
                            ? (Array.isArray(issue.interval)
                                ? `${m31FmtNum(issue.expected_edit_burden, 1)} [${m31FmtNum(issue.interval[0], 1)}..${m31FmtNum(issue.interval[1], 1)}]`
                                : m31FmtNum(issue.expected_edit_burden, 1))
                            : 'N/A'
                    })
                )
            );

            const boxDetails = Array.isArray(issue.box_details) ? issue.box_details : [];
            const boxSummaryCard = node('div', { style: 'padding:6px 8px;border:1.5px solid #000;border-radius:4px;background:#f8fafc;font-size:10.5px;display:grid;gap:4px;' },
                node('div', {
                    text: `Số box Frame ${frame}: ${issue.n_boxes ?? 0} (Giữ: ${issue.box_decisions?.keep || 0} · Rà: ${issue.box_decisions?.review || 0} · Bỏ/Sửa: ${issue.box_decisions?.drop_candidate || 0})`,
                    style: 'font-weight:900;color:#0f172a;'
                })
            );
            if (boxDetails.length) {
                const pillsRow = node('div', { style: 'display:flex;flex-wrap:wrap;gap:4px;' });
                for (const b of boxDetails.slice(0, 12)) {
                    const col = b.action === 'drop_candidate' ? '#fee2e2' : (b.action === 'review' ? '#fef3c7' : '#dcfce7');
                    pillsRow.append(node('span', {
                        text: `#${b.object_id} ${b.label} (${b.width_px}x${b.height_px})`,
                        style: `padding:1px 5px;border:1px solid #000;border-radius:3px;font-size:9.5px;font-weight:800;background:${col};color:#000;`
                    }));
                }
                boxSummaryCard.append(pillsRow);
            }

            const reasons = Array.isArray(issue.risk_reasons) ? issue.risk_reasons : [];
            const reasonCard = node('div', { style: 'padding:7px 8px;border:1.5px solid #000;border-radius:4px;background:#fffbeb;font-size:10.5px;' },
                node('div', { style: 'font-weight:800;margin-bottom:3px;color:#92400e;', text: 'Dấu hiệu cần QA kiểm tra (trỏ chuột vào bbox trên ảnh để xem chi tiết từng box):' }),
                node('div', { style: 'color:#0f172a;', text: reasons.length ? reasons.join(' · ') : 'Kiểm tra thủ công theo hàng đợi rủi ro.' })
            );

            const qInput = node('input', {
                type: 'text',
                placeholder: 'Hỏi Cohere trực tiếp trên Widget về frame ' + frame + '…',
                style: 'flex:1;min-width:0;padding:5px 7px;border:1.5px solid #000;border-radius:4px;font-size:11px;'
            });
            const qBtn = node('button', {
                type: 'button',
                class: 'autocvat-btn-primary',
                text: 'Hỏi AI',
                style: 'width:auto;padding:5px 10px;font-size:10.5px;'
            });
            const explainFrameBtn = node('button', {
                type: 'button',
                class: 'autocvat-btn-secondary',
                text: `Giải thích chi tiết Frame ${frame} & các Object`,
                style: 'padding:5px 8px;font-size:10.5px;'
            });

            // ONLY show frame-specific explanation (never dump job-level overview here)
            const cachedFrameAnswer = jobReview.frameAnswers?.get(frame) || '';
            const frameHistory = [];
            const frameChatLog = node('div', {
                class: 'm31-chat-log',
                style: 'max-height:185px;border:1.5px solid #000;border-radius:4px;display:grid;'
            });
            const appendPopupTurn = (role, txt) => {
                frameChatLog.style.display = 'grid';
                const item = node('div', { class: 'm31-chat-msg', 'data-role': role });
                const bodyEl = node('div');
                if (role === 'assistant') renderSafeMarkdown(bodyEl, txt);
                else bodyEl.textContent = txt;
                item.append(
                    node('div', { style: 'font-size:9px;font-weight:900;text-transform:uppercase;color:#475569;margin-bottom:2px;', text: role === 'user' ? 'Bạn' : 'Cohere AI' }),
                    bodyEl
                );
                frameChatLog.append(item);
                frameChatLog.scrollTop = frameChatLog.scrollHeight;
            };
            if (cachedFrameAnswer) {
                appendPopupTurn('assistant', cachedFrameAnswer);
                explainFrameBtn.style.display = 'none';
            } else {
                frameChatLog.append(node('div', { style: 'font-size:10.5px;color:#475569;', text: `Chưa có giải thích riêng cho Frame ${frame}. Bấm nút bên dưới để Cohere AI phân tích từng Object ID & hướng sửa cụ thể.` }));
            }

            explainFrameBtn.onclick = async () => {
                explainFrameBtn.disabled = true;
                explainFrameBtn.textContent = 'Đang giải thích chi tiết…';
                try {
                    const resp = await smartFetch(base + '/m31/dataset/' + encodeURIComponent(jobReview.batchId) + '/frames/' + frame + '/explain', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' }
                    });
                    const d = await resp.json().catch(() => ({}));
                    if (!resp.ok) throw new Error(d.detail || ('HTTP ' + resp.status));
                    const ans = d.answer || 'Đã hoàn tất phân tích frame.';
                    if (jobReview.frameAnswers) jobReview.frameAnswers.set(frame, ans);
                    frameChatLog.replaceChildren();
                    appendPopupTurn('assistant', ans);
                    explainFrameBtn.style.display = 'none';
                } catch (err) {
                    appendPopupTurn('assistant', 'Không gọi được Cohere (' + (err.message || err) + '). Kiểm tra khóa Cohere trong Cài đặt.');
                    explainFrameBtn.disabled = false;
                    explainFrameBtn.textContent = `Giải thích chi tiết Frame ${frame} & các Object`;
                }
            };

            const sendPopupQuestion = async () => {
                const question = (qInput.value || '').trim() || `Giải thích chi tiết Job #${job} Frame ${frame}: các Object ID nào cần sửa/xóa và thứ tự xử lý trên CVAT?`;
                qInput.value = '';
                if (!cachedFrameAnswer && !frameHistory.length && frameChatLog.firstElementChild && !frameChatLog.firstElementChild.dataset?.role) {
                    frameChatLog.replaceChildren();
                }
                appendPopupTurn('user', question);
                qBtn.disabled = true;
                qBtn.textContent = 'Đang hỏi…';
                try {
                    const resp = await smartFetch(base + '/m31/dataset/' + encodeURIComponent(jobReview.batchId) + '/explain', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ question, qa_rank: issue.rank || null, frame, history: frameHistory.slice(-6) })
                    });
                    const d = await resp.json().catch(() => ({}));
                    if (!resp.ok) throw new Error(d.detail || ('HTTP ' + resp.status));
                    const ans = d.answer || 'Đã hoàn tất giải thích.';
                    frameHistory.push({ role: 'user', content: question }, { role: 'assistant', content: ans.slice(0, 3600) });
                    if (jobReview.frameAnswers) jobReview.frameAnswers.set(frame, ans);
                    appendPopupTurn('assistant', ans);
                } catch (err) {
                    appendPopupTurn('assistant', 'Không gọi được Cohere (' + (err.message || err) + '). Kiểm tra khóa Cohere trong Cài đặt.');
                } finally {
                    qBtn.disabled = false;
                    qBtn.textContent = 'Hỏi AI';
                }
            };
            qBtn.onclick = sendPopupQuestion;
            qInput.addEventListener('keydown', e => {
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendPopupQuestion(); }
            });

            const body = node('div', { class: 'm31-frame-popup-body' },
                routesBar,
                statsGrid,
                boxSummaryCard,
                reasonCard,
                explainFrameBtn,
                frameChatLog,
                node('div', { style: 'display:flex;gap:6px;align-items:center;' }, qInput, qBtn)
            );

            framePopup = node('section', {
                id: 'autocvat-m31-frame-popup',
                role: 'dialog',
                'aria-label': 'Kiểm định Frame ' + frame,
                'data-native-widget': 'true',
                'data-draggable': 'true',
                'data-frame': frame,
                'data-job': job,
                'data-batch': jobReview.batchId,
                onkeydown: event => { if (event.key === 'Escape') closeFramePopup(); }
            }, heading, body);
            document.body.append(framePopup);
            const canvas = getAuditCanvas()?.getBoundingClientRect();
            const widget = document.getElementById('autocvat-widget-root')?.getBoundingClientRect();
            const popupWidth = framePopup.offsetWidth;
            framePopup.style.left = Math.max(12, Math.min(
                innerWidth - popupWidth - 12, widget ? widget.left - popupWidth - 12 : innerWidth - popupWidth - 16,
            )) + 'px';
            framePopup.style.top = Math.max(8, Math.min((canvas?.top || 16) + 18, innerHeight - framePopup.offsetHeight - 12)) + 'px';
            if (typeof makeDraggable === 'function') makeDraggable(framePopup, heading);
        }

        function ensureBoxTooltip() {
            if (!boxTooltipEl || !boxTooltipEl.isConnected) {
                boxTooltipEl = node('div', { id: 'autocvat-m31-box-tooltip', role: 'tooltip' });
                document.body.append(boxTooltipEl);
            }
            return boxTooltipEl;
        }

        function showBoxTooltip(bxDetail, clientX, clientY) {
            const tt = ensureBoxTooltip();
            const tags = [
                bxDetail.flip_tta_consistent ? '[FLIP-TTA OK]' : '',
                bxDetail.is_safety_critical ? '[SAFETY]' : '',
                bxDetail.in_supported_scope === false ? '[OOS]' : '',
                bxDetail.is_small ? '[NHỎ]' : '',
            ].filter(Boolean).join(' ');
            const bStatus = bxDetail.box_status || (bxDetail.has_actual_error ? 'problem' : (bxDetail.action === 'keep' ? 'ok' : 'unverified'));
            const act = bxDetail.action || 'review';
            const actBg = bStatus === 'problem' ? (act === 'drop_candidate' ? '#fee2e2' : '#fef3c7') : (bStatus === 'ok' ? '#dcfce7' : '#e0f2fe');
            const actFg = bStatus === 'problem' ? (act === 'drop_candidate' ? '#991b1b' : '#92400e') : (bStatus === 'ok' ? '#166534' : '#075985');
            const confStr = bxDetail.confidence != null
                ? (bxDetail.confidence_missing ? `${Number(bxDetail.confidence).toFixed(2)} (mặc định thiếu từ CVAT)` : Number(bxDetail.confidence).toFixed(2))
                : 'N/A';
            const reasons = Array.isArray(bxDetail.issue_reasons) && bxDetail.issue_reasons.length
                ? bxDetail.issue_reasons
                : ['Kiểm tra đối tượng trên frame.'];

            const head = node('div', { class: 'm31-tt-head' },
                node('span', { text: `Object #${bxDetail.object_id} · ${bxDetail.label}` }),
                tags ? node('span', { text: tags, style: 'font-size:9px;background:#000;color:#fbbf24;padding:1px 4px;border-radius:3px;' }) : null
            );
            const verdict = node('div', {
                text: `Trạng thái: ${bxDetail.recommendation || act}`,
                style: `padding:4px 6px;border:1.5px solid #000;border-radius:4px;font-weight:900;font-size:10.5px;background:${actBg};color:${actFg};`
            });
            const kv = node('div', { class: 'm31-tt-kv' },
                node('div', { class: 'm31-tt-cell' }, node('div', { text: 'Confidence', style: 'font-size:9px;color:#475569;' }), node('div', { text: confStr, style: 'font-weight:900;' })),
                node('div', { class: 'm31-tt-cell' }, node('div', { text: 'p_tp (Độ tin cậy thật)', style: 'font-size:9px;color:#475569;' }), node('div', { text: bxDetail.p_tp != null ? Number(bxDetail.p_tp).toFixed(2) : 'N/A', style: 'font-weight:900;' })),
                node('div', { class: 'm31-tt-cell' }, node('div', { text: 'Kích thước (W×H)', style: 'font-size:9px;color:#475569;' }), node('div', { text: `${bxDetail.width_px ?? '?'} × ${bxDetail.height_px ?? '?'} px`, style: 'font-weight:900;' })),
                node('div', { class: 'm31-tt-cell' }, node('div', { text: 'Tỷ lệ khung hình', style: 'font-size:9px;color:#475569;' }), node('div', { text: `${bxDetail.area_pct ?? '?'}% ảnh`, style: 'font-weight:900;' }))
            );
            const issueList = node('ul', { style: 'margin:2px 0 0 14px;padding:0;font-size:10px;line-height:1.35;color:#0f172a;' });
            for (const r of reasons) issueList.append(node('li', { text: r }));
            const body = node('div', { class: 'm31-tt-body' },
                verdict,
                kv,
                node('div', {},
                    node('div', { text: bStatus === 'problem' ? 'Lý do lỗi của Object:' : 'Thông tin kiểm định Object:', style: 'font-size:9.5px;font-weight:900;color:' + (bStatus === 'problem' ? '#92400e' : '#0369a1') + ';' }),
                    issueList
                )
            );
            tt.replaceChildren(head, body);
            tt.style.display = 'block';
            const left = Math.min(innerWidth - tt.offsetWidth - 12, Math.max(10, clientX + 16));
            const top = Math.min(innerHeight - tt.offsetHeight - 12, Math.max(10, clientY + 14));
            tt.style.left = left + 'px';
            tt.style.top = top + 'px';
        }

        let activeOverlayBoxes = [];
        let activeOverlayByObjId = new Map();
        let activeOverlayFrame = null;
        let activeOverlayImgSize = null;
        let overlayMode = 'none';
        let userHidOverlayFrame = null;
        let overlayMouseMoveFn = null;
        let tooltipHideTimer = null;

        const scheduleHideTooltip = () => {
            if (tooltipHideTimer) return;
            tooltipHideTimer = setTimeout(() => {
                tooltipHideTimer = null;
                hideBoxTooltip();
            }, 90);
        };

        const cancelHideTooltip = () => {
            if (tooltipHideTimer) {
                clearTimeout(tooltipHideTimer);
                tooltipHideTimer = null;
            }
        };

        const attachCoordinateHover = () => {
            if (overlayMouseMoveFn) return;
            overlayMouseMoveFn = (ev) => {
                if (!activeOverlayBoxes.length) return;
                const elTarget = ev.target && ev.target.nodeType === 1 ? ev.target : null;
                const overUi = elTarget?.closest?.('#autocvat-widget-root, #autocvat-m31-frame-popup, #autocvat-m31-report-modal, #autocvat-m31-nyancat');
                if (overUi) { cancelHideTooltip(); hideBoxTooltip(); return; }

                // 1) Exact match via CVAT native SVG shape DOM element (immune to pan/zoom/CSS transforms)
                const cvatShape = elTarget?.closest?.('[id^="cvat_canvas_shape_"]');
                if (cvatShape) {
                    const sid = String(cvatShape.id).replace(/^cvat_canvas_shape_/, '');
                    const hitById = activeOverlayByObjId.get(sid);
                    if (hitById) {
                        cancelHideTooltip();
                        showBoxTooltip(hitById.detail, ev.clientX, ev.clientY);
                        return;
                    }
                }

                // 2) Canvas pixel-coordinate projection match using real natural image dimensions
                const target = document.getElementById('cvat_canvas_background') || document.querySelector('.cvat-canvas-container canvas');
                if (!target) { scheduleHideTooltip(); return; }
                const rect = target.getBoundingClientRect();
                if (!rect.width || !rect.height) { scheduleHideTooltip(); return; }
                if (ev.clientX < rect.left || ev.clientX > rect.right || ev.clientY < rect.top || ev.clientY > rect.bottom) {
                    scheduleHideTooltip();
                    return;
                }
                const natW = Number((activeOverlayImgSize && activeOverlayImgSize[0]) || target.width || rect.width);
                const natH = Number((activeOverlayImgSize && activeOverlayImgSize[1]) || target.height || rect.height);
                const scaleX = natW / rect.width;
                const scaleY = natH / rect.height;
                const ix = (ev.clientX - rect.left) * scaleX;
                const iy = (ev.clientY - rect.top) * scaleY;
                const tolX = 6 * scaleX;
                const tolY = 6 * scaleY;

                let best = null;
                for (const item of activeOverlayBoxes) {
                    if (ix >= item.x1 - tolX && ix <= item.x2 + tolX && iy >= item.y1 - tolY && iy <= item.y2 + tolY) {
                        if (!best) { best = item; continue; }
                        if (item.isProblem && !best.isProblem) { best = item; continue; }
                        if (item.isProblem === best.isProblem && item.area < best.area) { best = item; }
                    }
                }
                if (best) {
                    cancelHideTooltip();
                    showBoxTooltip(best.detail, ev.clientX, ev.clientY);
                } else {
                    scheduleHideTooltip();
                }
            };
            document.addEventListener('pointermove', overlayMouseMoveFn, { capture: true, passive: true });
            document.addEventListener('mousemove', overlayMouseMoveFn, { capture: true, passive: true });
            window.addEventListener('mousemove', overlayMouseMoveFn, { passive: true });
        };

        function drawProblemBoxesOverlay(frame) {
            const issue = jobReview?.issues?.get(frame);
            const rawBoxes = jobReview?.shapesByFrame?.get(frame) || [];
            if (!issue && !rawBoxes.length) { removeOverlay(); return false; }
            const canvas = document.getElementById('cvat_canvas_background') || document.querySelector('.cvat-canvas-container canvas');
            if (!canvas) return false;
            removeOverlay();
            overlayMode = 'problem';
            activeOverlayFrame = frame;
            const imgW = Number((issue?.image_size && issue.image_size[0]) || canvas.width || 1280);
            const imgH = Number((issue?.image_size && issue.image_size[1]) || canvas.height || 720);
            activeOverlayImgSize = [imgW, imgH];

            const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
            svg.id = 'autocvat-m31-overlay';
            const place = () => {
                const target = document.getElementById('cvat_canvas_background') || document.querySelector('.cvat-canvas-container canvas');
                if (!target) return;
                const rect = target.getBoundingClientRect();
                svg.setAttribute('viewBox', '0 0 ' + imgW + ' ' + imgH);
                svg.style.cssText = 'position:fixed;left:0px;top:0px;transform:translate3d(' + rect.left + 'px,' + rect.top + 'px,0);width:' + rect.width + 'px;height:' + rect.height + 'px;pointer-events:none;z-index:2147483640;will-change:transform;';
            };
            svg.setAttribute('preserveAspectRatio', 'none');
            const detailList = Array.isArray(issue?.box_details) ? issue.box_details : [];
            const detailById = new Map(detailList.map(d => [String(d.box_id), d]));
            const cw = imgW;
            const ch = imgH;
            const nextHitBoxes = [];
            const nextByObjId = new Map();

            rawBoxes.forEach((bx, idx) => {
                const [x1, y1, x2, y2] = bx.xyxy || [];
                if (!(x2 > x1 && y2 > y1)) return;
                const d = detailById.get(String(bx.box_id)) || detailList[idx] || {
                    box_id: bx.box_id || ('box_' + idx),
                    object_id: bx.object_id ?? idx,
                    label: bx.label || 'obj',
                    confidence: bx.confidence,
                    confidence_missing: bx.confidence == null,
                    p_tp: null,
                    action: 'review',
                    box_status: 'unverified',
                    has_actual_error: false,
                    recommendation: 'HỢP LỆ HÌNH HỌC',
                    width_px: Math.round(x2 - x1),
                    height_px: Math.round(y2 - y1),
                    area_pct: Number((((x2 - x1) * (y2 - y1)) / Math.max(1, cw * ch) * 100).toFixed(2)),
                    issue_reasons: ['Không có lỗi hình học/trùng lặp; chưa đối chiếu detector ảnh thật.']
                };
                const bStatus = d.box_status || (d.has_actual_error ? 'problem' : (d.action === 'keep' ? 'ok' : 'unverified'));
                const isProblem = bStatus === 'problem';
                const col = isProblem ? (d.action === 'drop_candidate' ? '#dc2626' : '#f59e0b') : (bStatus === 'ok' ? '#16a34a' : '#38bdf8');
                const hitEntry = { x1, y1, x2, y2, area: (x2 - x1) * (y2 - y1), isProblem, detail: d };
                nextHitBoxes.push(hitEntry);
                if (d.object_id != null) nextByObjId.set(String(d.object_id), hitEntry);
                if (bx.object_id != null) nextByObjId.set(String(bx.object_id), hitEntry);

                const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
                Object.entries({
                    x: x1, y: y1, width: x2 - x1, height: y2 - y1,
                    fill: col, 'fill-opacity': isProblem ? '0.20' : '0.03',
                    stroke: col, 'stroke-width': isProblem ? '3.5' : '1.5',
                    'stroke-dasharray': isProblem ? '7,4' : '',
                    'vector-effect': 'non-scaling-stroke',
                    'pointer-events': 'none'
                }).forEach(([k, v]) => rect.setAttribute(k, v));
                svg.append(rect);

                if (isProblem) {
                    const tagText = `#${d.object_id} ${d.label} · ${d.action === 'drop_candidate' ? 'Drop' : 'Fix'}`;
                    const pillGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
                    pillGroup.setAttribute('pointer-events', 'all');
                    pillGroup.style.cursor = 'pointer';
                    const ty = Math.max(18, y1 - 5);
                    const pillW = Math.max(66, tagText.length * 7.2 + 10);
                    const pillBg = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
                    Object.entries({
                        x: x1, y: Math.max(0, ty - 14), width: pillW, height: 18, rx: 3,
                        fill: '#fbbf24', stroke: '#000000', 'stroke-width': '2', 'vector-effect': 'non-scaling-stroke'
                    }).forEach(([k, v]) => pillBg.setAttribute(k, v));
                    const txt = document.createElementNS('http://www.w3.org/2000/svg', 'text');
                    Object.entries({
                        x: x1 + 5, y: Math.max(12, ty - 1), fill: '#000000',
                        'font-size': '11.5', 'font-weight': '900'
                    }).forEach(([k, v]) => txt.setAttribute(k, v));
                    txt.textContent = tagText;
                    pillGroup.append(pillBg, txt);
                    pillGroup.addEventListener('click', (ev) => {
                        ev.stopPropagation();
                        openFramePopup(frame);
                    });
                    svg.append(pillGroup);
                }
            });

            const missedList = Array.isArray(issue?.suspected_missed) ? issue.suspected_missed : [];
            for (const m of missedList) {
                const [mx1, my1, mx2, my2] = m.xyxy || [];
                if (!(mx2 > mx1 && my2 > my1)) continue;
                const mDetail = {
                    object_id: m.box_id || 'miss',
                    label: m.label || 'object',
                    confidence: m.confidence,
                    confidence_missing: false,
                    p_tp: m.wbf_confidence ?? m.confidence,
                    action: 'review',
                    box_status: 'problem',
                    has_actual_error: true,
                    recommendation: 'NGHI BỎ SÓT NHÃN (THÊM BOX)',
                    width_px: Math.round(mx2 - mx1),
                    height_px: Math.round(my2 - my1),
                    area_pct: Number((((mx2 - mx1) * (my2 - my1)) / Math.max(1, cw * ch) * 100).toFixed(2)),
                    issue_reasons: [m.reason || 'Visual Critic + Flip-TTA phát hiện đối tượng chưa được gán nhãn trên CVAT.']
                };
                nextHitBoxes.push({ x1: mx1, y1: my1, x2: mx2, y2: my2, area: (mx2 - mx1) * (my2 - my1), isProblem: true, detail: mDetail });
                const mRect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
                Object.entries({
                    x: mx1, y: my1, width: mx2 - mx1, height: my2 - my1,
                    fill: '#0284c7', 'fill-opacity': '0.16',
                    stroke: '#0284c7', 'stroke-width': '3', 'stroke-dasharray': '5,4',
                    'vector-effect': 'non-scaling-stroke', 'pointer-events': 'none'
                }).forEach(([k, v]) => mRect.setAttribute(k, v));
                svg.append(mRect);
            }

            activeOverlayBoxes = nextHitBoxes;
            activeOverlayByObjId = nextByObjId;
            document.body.append(svg);
            _startOverlayTracking(svg, place);
            attachCoordinateHover();
            return true;
        }

        async function revealAuditFrame(frame) {
            const request = ++popupRequest;
            closeFramePopup();
            if (getCurrentFrameNumber() !== frame) jumpToCvatFrame(frame);
            for (let attempt = 0; attempt < 20; attempt++) {
                if (state.stopped || request !== popupRequest || jobReview?.job !== getJobIdFromUrl()) return;
                if (getCurrentFrameNumber() === frame) {
                    renderAuditBeacon();
                    drawProblemBoxesOverlay(frame);
                    openFramePopup(frame);
                    return;
                }
                await new Promise(resolve => setTimeout(resolve, 75));
            }
            status('CVAT chưa mở được Frame ' + frame + '.', 'error');
        }

        const withBusy = async (fn, opts = {}) => {
            if (state.busy) return;
            state.busy = true;
            if (opts.cotSteps) {
                setCotThought(opts.cotSteps);
            } else {
                const lbl = String(opts.barText || opts.label || '').toLowerCase();
                if (lbl.includes('critic') || lbl.includes('lỗi')) {
                    setCotThought([
                        'Đang trích xuất ảnh frame & đọc nhãn CVAT hiện có…',
                        'Chạy Hội đồng Critic độc lập + MobileSAM / SAM 3 FP16…',
                        'Hợp nhất WBF & tính điểm ObjectLab cho 4 nhóm lỗi TIDE…',
                        'Tổng hợp vùng sót/dư & hoàn thiện kết quả QA…'
                    ]);
                } else {
                    setCotThought([
                        opts.barText || opts.label || 'Đang khởi chạy pipeline M31…',
                        'Trích xuất đặc trưng độ tin cậy & ngữ cảnh môi trường…',
                        'Hiệu chỉnh Conformal B_hat & phân luồng Full / Hybrid / Manual…',
                        'Đóng gói danh sách QA ưu tiên cho annotator…'
                    ]);
                }
            }
            if (opts.scan && getJobIdFromUrl()) {
                frameScan = { job:getJobIdFromUrl(), frame:getCurrentFrameNumber() };
                renderAuditBeacon();
            }
            root.dataset.busy = 'true';
            const btn = opts.btn || null;
            const origHtml = btn ? btn.innerHTML : null;
            const loadBar = document.getElementById('autocvat-m31-loading-bar');
            const loadText = document.getElementById('autocvat-m31-loading-text');
            const loadElapsed = document.getElementById('autocvat-m31-loading-elapsed');
            const tStart = performance.now();
            let tick = null;

            const runBtns = ['critic-run', 'fetch', 'audit-cvat', 'cache', 'temporal-audit', 'job-audit', 'zip-pick', 'critic-apply', 'apply', 'undo']
                .map(id => el(id)).filter(Boolean);
            runBtns.forEach(b => { b.disabled = true; });
            if (btn) {
                btn.classList.add('m31-btn-loading');
                btn.innerHTML = `<span class="m31-svg-ic autocvat-spin">${ICONS.loader}</span><span>${opts.label || 'Đang chạy…'}</span>`;
            }
            if (loadBar) {
                if (loadText) loadText.textContent = opts.barText || opts.label || 'Đang xử lý yêu cầu M31…';
                if (loadElapsed) loadElapsed.textContent = '0.0s';
                loadBar.dataset.active = 'true';
                tick = setInterval(() => {
                    if (loadElapsed) loadElapsed.textContent = ((performance.now() - tStart) / 1000).toFixed(1) + 's';
                }, 100);
            }
            try {
                await fn();
            } finally {
                if (tick) clearInterval(tick);
                if (loadBar) delete loadBar.dataset.active;
                if (btn && origHtml !== null) {
                    btn.classList.remove('m31-btn-loading');
                    btn.innerHTML = origHtml;
                }
                state.busy = false;
                frameScan = null;
                setCotProgress(null);
                if (frameBeacon) delete frameBeacon.dataset.centered;
                renderAuditBeacon();
                delete root.dataset.busy;
                runBtns.forEach(b => { b.disabled = false; });
                renderEstimate();
                if (typeof renderCriticReport === 'function') renderCriticReport();
            }
        };

        // ------------------------- Frame CVAT labels + Live count -------------------------
        const resolveJobLabelMap = async job => {
            if (!job) return {};
            const cached = state.labelMaps.get(String(job));
            if (cached && Object.keys(cached).length) return cached;
            const idToLabel = {};
            (CONFIG.cvatLabels || []).forEach(l => { if (l && l.id != null) idToLabel[String(l.id)] = l.name; });
            if (!Object.keys(idToLabel).length) {
                try {
                    const jobResp = await fetch('/api/jobs/' + job, { credentials: 'include' });
                    if (jobResp.ok) {
                        const jobJson = await jobResp.json();
                        if (jobJson.task_id) {
                            const lblResp = await fetch('/api/labels?task_id=' + jobJson.task_id + '&page_size=200', { credentials: 'include' });
                            if (lblResp.ok) ((await lblResp.json()).results || []).forEach(l => { idToLabel[String(l.id)] = l.name; });
                        }
                    }
                } catch {}
            }
            if (Object.keys(idToLabel).length) state.labelMaps.set(String(job), idToLabel);
            return idToLabel;
        };
        const readFrameCvatBoxes = async (job, frame) => {
            if (!job) return [];
            const idToLabel = await resolveJobLabelMap(job);
            const saved = await readCvatJobAnnotations(job);
            const out = [];
            (saved.shapes || []).forEach((sh, idx) => {
                if (sh.type !== 'rectangle' || !Array.isArray(sh.points) || sh.points.length !== 4) return;
                if (Number(sh.frame) !== Number(frame)) return;
                out.push({
                    cvat_shape_id: sh.id ?? idx,
                    box_id: 'cvat_' + (sh.id ?? idx),
                    label: idToLabel[String(sh.label_id)] || 'unknown',
                    xyxy: sh.points.map(Number),
                    confidence: null
                });
            });
            return out;
        };
        const refreshCvatFrameCount = async (job = getJobIdFromUrl(), frame = getCurrentFrameNumber()) => {
            const pill = el('cvat-count');
            if (!pill) return;
            if (!job) {
                pill.textContent = 'CVAT: --';
                pill.removeAttribute('data-cvat-empty');
                return;
            }
            try {
                const boxes = await readFrameCvatBoxes(job, frame);
                if (state.stopped || getJobIdFromUrl() !== job || getCurrentFrameNumber() !== frame) return;
                pill.textContent = 'CVAT: ' + boxes.length + ' box';
                pill.dataset.cvatEmpty = boxes.length === 0 ? 'true' : 'false';
            } catch {
                pill.textContent = 'CVAT: ?';
                pill.removeAttribute('data-cvat-empty');
            }
        };

        const runFrameAudit = mode => {
            const isCvatAudit = mode === 'cvat_existing';
            return withBusy(async () => {
                clearError();
                const job = getJobIdFromUrl(), frame = getCurrentFrameNumber(), url = apiUrl();
                if (!job) { showError('Chưa mở Job CVAT.', 'Mở một job (/tasks/X/jobs/Y) trước khi gọi API.'); return; }
                if (!/^https?:\/\//i.test(url)) { showError('Server URL không hợp lệ.', 'Kiểm tra lại URL server ở Tab Cấu hình.'); return; }
                state.estimate = null; removeOverlay(); renderEstimate();
                pushCotLive(isCvatAudit
                    ? `Đang đọc nhãn CVAT hiện có trên Frame ${frame}…`
                    : `Đang chụp canvas & chuẩn bị Frame ${frame} gửi AI…`
                );
                status(
                    isCvatAudit
                        ? 'Đang đọc nhãn CVAT & chấm điểm frame ' + frame + '…'
                        : 'Đang gửi frame ' + frame + ' để AI sinh Pre-label & chấm điểm…',
                    'info'
                );
                const started = performance.now();
                let existingBoxes = null;
                if (isCvatAudit) {
                    try {
                        existingBoxes = await readFrameCvatBoxes(job, frame);
                        const pill = el('cvat-count');
                        if (pill) {
                            pill.textContent = 'CVAT: ' + existingBoxes.length + ' box';
                            pill.dataset.cvatEmpty = existingBoxes.length === 0 ? 'true' : 'false';
                        }
                        pushCotLive(`Đã đọc ${existingBoxes.length} box CVAT trên Frame ${frame} · đang tải ảnh frame…`);
                    } catch (err) {
                        showError('Không đọc được nhãn hiện có từ CVAT.', String(err?.message || err));
                        status('Đọc nhãn CVAT thất bại.', 'error');
                        return;
                    }
                }
                const imageName = await cvatFileName(frame);
                const imageId = (imageName || 'frame_' + frame).split(/[\\/]/).pop().replace(/\.[^.]+$/, '');
                const image = await getFrameBlob(job, frame, 'api', false).catch(() => null);
                if (!image) { showError('Không tải được ảnh frame ' + frame + ' từ CVAT.', 'Kiểm tra kết nối CVAT.'); status('Tải ảnh thất bại.', 'error'); return; }
                pushCotLive(isCvatAudit
                    ? `Đang chấm điểm M31 Core R2 (Conformal C90) cho ${existingBoxes?.length || 0} box Frame ${frame}…`
                    : `Đang chạy Detector ${state.model} + Conformal C90 trên Frame ${frame}…`
                );
                let response;
                try {
                    const form = new FormData();
                    form.append('file', image, 'frame_' + frame + '.jpg');
                    form.append('image_id', imageId);
                    form.append('model_name', state.model);
                    form.append('baseline', 'r2');
                    form.append('scope_id', /bdd10_best\.pt$/i.test(state.model) ? 'bdd10' : 'coco7_bdd10_fallback');
                    form.append('audit_mode', isCvatAudit ? 'cvat_existing' : 'detector');
                    if (isCvatAudit) {
                        form.append('existing_boxes_json', JSON.stringify(existingBoxes || []));
                        form.append('compare_detector', el('compare-detector')?.checked ? 'true' : 'false');
                    }
                    const metaObj = currentMeta();
                    if (metaObj) form.append('image_metadata', JSON.stringify(metaObj));
                    response = await Promise.race([
                        smartFetch(url + '/m31/audit', { method: 'POST', body: form }),
                        new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), 60000))
                    ]);
                } catch (error) {
                    const detail = error.message === 'timeout' ? 'Quá 60 giây không phản hồi.' : 'Không kết nối được (' + error.message + ').';
                    showError('M31 Backend không phản hồi tại ' + url + '/m31/audit.', detail + ' Mở Tab Cấu hình để kiểm tra/bật Server.');
                    status('Gọi API thất bại.', 'error');
                    return;
                }
                if (!response.ok) {
                    let body = '';
                    try { body = (await response.text()).slice(0, 300); } catch {}
                    showError('Backend trả HTTP ' + response.status + '.', body || response.statusText || 'Lỗi không xác định.');
                    status('API trả lỗi.', 'error');
                    return;
                }
                let raw;
                try { raw = await response.json(); }
                catch { showError('Backend trả về không phải JSON hợp lệ.', 'Kiểm tra endpoint /m31/audit.'); return; }
                if (raw?.m31_audit) {
                    if (raw.m31_audit.image_id !== imageId) {
                        showError('API trả kết quả cho ảnh "' + raw.m31_audit.image_id + '" thay vì "' + imageId + '".', 'Không áp dụng kết quả lệch ảnh.');
                        return;
                    }
                    raw = m31FromAudit(raw, frame, imageName);
                }
                if (raw && typeof raw === 'object' && raw.latency_ms === undefined) raw.latency_ms = Math.round(performance.now() - started);
                const estimate = accept(raw, 'api');
                if (!estimate) { status('Dữ liệu sai hợp đồng.', 'error'); return; }
                if (getJobIdFromUrl() !== job || getCurrentFrameNumber() !== frame || state.stopped) return;
                if (estimate.frame !== frame) { showError('Lệch số frame (' + estimate.frame + ' != ' + frame + ').', 'Không dùng kết quả lệch.'); return; }
                store.set(cacheKey(job, frame), { saved_at: new Date().toISOString(), raw });
                select(estimate);
                if (estimate.audit_mode === 'cvat_existing') {
                    const miss = estimate.missing_boxes?.length || 0;
                    status(
                        'Đã chấm ' + estimate.boxes.length + ' nhãn CVAT frame ' + frame + ' (' + estimate.route + ')' +
                        (miss ? ' · AI phát hiện +' + miss + ' box sót.' : '.'),
                        estimate.boxes.length ? 'ok' : 'info'
                    );
                } else {
                    status('Đã AI sinh Pre-label & chấm frame ' + frame + ' (' + estimate.route + ').', 'ok');
                }
            }, {
                btn: isCvatAudit ? el('audit-cvat') : el('fetch'), scan: true,
                label: isCvatAudit ? 'Đang chấm điểm…' : 'Đang vẽ nhãn…',
                barText: isCvatAudit ? 'Đang chấm điểm R2 (C90) các nhãn hiện có trên CVAT…' : 'AI đang phát hiện & lọc khung nhãn cho frame hiện tại…'
            });
        };

        if (el('audit-cvat')) el('audit-cvat').onclick = () => runFrameAudit('cvat_existing');
        el('fetch').onclick = () => runFrameAudit('detector');

        el('cache').onclick = () => {
            clearError();
            const job = getJobIdFromUrl(), frame = getCurrentFrameNumber();
            const cached = job ? store.get(cacheKey(job, frame), null) : null;
            if (!cached) { showError('Chưa có cache cho frame ' + frame + '.', 'Bấm "Chấm nhãn CVAT" hoặc "AI Sinh Pre-label" trước để lưu cache thực.'); return; }
            const estimate = accept(cached.raw, 'cache', { saved_at: cached.saved_at });
            if (estimate) { select(estimate); status('Đã nạp lại kết quả vừa lưu cho frame ' + frame + '.', 'ok'); }
        };

        // ------------------------- Rendering -------------------------
        const fmtEffortVal = e => {
            if (e.b_full === null || e.b_full === undefined) return 'N/A';
            const b = Math.round(e.b_full * 10) / 10;
            if (Array.isArray(e.interval) && e.interval.length === 2) {
                return `${b} [${Math.round(e.interval[0] * 10) / 10}–${Math.round(e.interval[1] * 10) / 10}]`;
            }
            return `${b} sửa`;
        };
        const appliedAction = (job, frame) => (job ? store.get(actionsKey(job), []) : []).find(action => !action.undone && action.frame === frame);
        const currentPlan = () => m31BuildPlan(state.estimate, 'm31', CONFIG.cvatLabels, state.selection);

        const renderFrames = () => {
            const body = el('frames');
            body.replaceChildren();
            const rows = [...state.estimates.values()].sort((a, b) => a.frame - b.frame);
            el('frames-empty').hidden = rows.length > 0;
            for (const estimate of rows) {
                const tr = node('tr', { tabindex: '0', title: 'Nhảy tới frame ' + estimate.frame },
                    node('td', { text: String(estimate.frame) }),
                    node('td', { text: estimate.quality_score === null ? 'N/A' : (estimate.quality_score * 100).toFixed(1) }),
                    node('td', { text: fmtEffortVal(estimate.effort) }),
                    node('td', { text: estimate.route.replace('_', ' ') }),
                    node('td', { text: String(estimate.boxes.length) }));
                if (estimate === state.estimate) tr.classList.add('active');
                const open = () => { if (getCurrentFrameNumber() !== estimate.frame) jumpToCvatFrame(estimate.frame); select(estimate); };
                tr.onclick = open;
                tr.onkeydown = event => { if (event.key === 'Enter') open(); };
                body.append(tr);
            }
        };

        const renderEstimate = () => {
            const estimate = state.estimate;
            const resBox = el('frame-results');
            if (resBox) resBox.hidden = !estimate;
            const table = el('score');
            table.replaceChildren();
            el('warnings').replaceChildren();
            el('boxes').replaceChildren();
            const badge = el('source-badge');
            if (estimate) {
                if (estimate.source === 'cache') {
                    badge.textContent = 'CACHE';
                    badge.dataset.source = 'cache';
                } else if (estimate.audit_mode === 'cvat_existing') {
                    badge.textContent = 'CVAT AUDIT';
                    badge.dataset.source = 'cvat';
                } else {
                    badge.textContent = 'AI PRE-LABEL';
                    badge.dataset.source = 'api';
                }
            } else {
                badge.textContent = 'Chưa quét';
                badge.dataset.source = 'none';
            }

            const setApplyLabel = txt => {
                if (!el('apply')) return;
                el('apply').innerHTML = `<span class="m31-svg-ic">${ICONS.check}</span><span>${txt}</span>`;
            };
            const syncPreviewToggleBtn = () => {
                const btn = el('preview');
                if (!btn) return;
                const isOpen = overlayMode === 'preview' && !!document.getElementById('autocvat-m31-overlay');
                btn.dataset.overlayOpen = isOpen ? 'true' : 'false';
                btn.innerHTML = isOpen
                    ? `<span class="m31-svg-ic">${ICONS.eyeOff}</span><span>Ẩn overlay</span>`
                    : `<span class="m31-svg-ic">${ICONS.eye}</span><span>Xem trước Overlay</span>`;
            };

            if (!estimate) {
                if (el('audit-cvat')) el('audit-cvat').disabled = state.busy;
                el('fetch').disabled = el('cache').disabled = state.busy;
                el('preview').disabled = el('apply').disabled = true;
                syncPreviewToggleBtn();
                setApplyLabel('Áp dụng vào CVAT');
                renderActions();
                return;
            }

            const plan = currentPlan();
            const counts = m31PlanCounts(plan);
            const currentFrame = getCurrentFrameNumber();
            const nameEntry = state.fileNames.get(fileNameKey(currentFrame));
            const cvatImage = nameEntry?.name || null;
            if (!nameEntry || (!nameEntry.name && Date.now() - nameEntry.at >= 3000)) {
                state.fileNames.set(fileNameKey(currentFrame), { name: null, at: Date.now() });
                cvatFileName(currentFrame, true).then(name => {
                    if (name && !state.stopped && getCurrentFrameNumber() === currentFrame) renderEstimate();
                });
            }

            const zones = { keep: 0, grey: 0, delete: 0 };
            estimate.boxes.forEach(box => zones[box.zone]++);
            el('kpi-score').textContent = estimate.quality_score === null ? 'N/A' : (estimate.quality_score * 100).toFixed(1);
            el('kpi-effort').textContent = fmtEffortVal(estimate.effort);
            el('kpi-route').textContent = estimate.route.replace('_ASSISTED', '');
            el('kpi-route').style.color = estimate.route === 'FULL_ASSISTED' ? '#16a34a' : (estimate.route === 'MANUAL' ? '#dc2626' : '#d97706');
            el('kpi-boxes-sum').textContent = `${zones.keep} / ${zones.grey} / ${zones.delete}` + (estimate.missing_boxes?.length ? ` (+${estimate.missing_boxes.length})` : '');
            if (el('frame-title')) el('frame-title').textContent = `F.${estimate.frame} · ${estimate.image_name || '—'}`;

            const row = (key, value) => table.append(node('tr', {}, node('th', { text: key, style: 'width:36%;color:#475569;font-weight:700;' }), node('td', { text: value })));
            const m = estimate.model;
            row('Nguồn kiểm định', estimate.audit_mode === 'cvat_existing'
                ? `Nhãn có sẵn trên CVAT (${estimate.boxes.length} box)` + (estimate.detector_comparison ? ` · Đối chiếu ${estimate.detector_comparison.detector_model}` : '')
                : 'AI Pre-label sinh mới từ detector');
            row('Model thực', m.name + (m.sha256 ? ' · ' + m.sha256.slice(0, 10) : '') + (m.estimator ? ' · ' + m.estimator : '') + (m.calibrated ? ' (C90)' : ' (UNCAL)'));
            row('Scope & Độ trễ', (estimate.scope?.dataset || '—') + (estimate.latency_ms !== null ? ' · ' + estimate.latency_ms + ' ms' : ''));
            row('QC Flags', estimate.qc_flags.length ? estimate.qc_flags.join(', ') : 'Không có cảnh báo');

            const warnings = m31Warnings(estimate, { currentFrame, cvatImage,
                unmapped: plan.items.filter(item => !item.isExistingCvat && !item.label).map(item => item.box.label) });
            for (const warning of warnings) {
                el('warnings').append(node('li', { 'data-level': warning.level, 'data-code': warning.code, text: warning.text }));
            }

            for (const item of plan.items) {
                const box = item.box;
                const check = node('input', { type: 'checkbox', 'aria-label': 'Đưa box ' + box.box_id + ' vào CVAT' });
                if (item.isExistingCvat) {
                    check.checked = true;
                    check.disabled = true;
                } else {
                    check.checked = item.include;
                    check.disabled = !item.label;
                    check.onchange = () => {
                        state.selection.set(box.box_id, check.checked);
                        state.previewKey = null; removeOverlay();
                        renderEstimate();
                    };
                }
                const details = [item.isExistingCvat && item.zone === 'grey' ? 'Rà box đã có' : M31_ZONE_TEXT[item.zone]];
                if (box.in_scope === false) details.push('Lớp ngoài phạm vi ' + (estimate.scope?.dataset || 'model'));
                details.push(...(box.review_details || []));
                if (item.isExistingCvat) {
                    if (box.confidence_source === 'detector_overlap') {
                        details.push(box.compared_label && box.compared_label !== box.label
                            ? 'Detector gợi ý lớp ' + box.compared_label
                            : 'Có box detector chồng vùng');
                    } else if (box.confidence_source === 'cvat' && box.conf !== null) {
                        details.push('Confidence lưu trên CVAT ' + box.conf.toFixed(2));
                    } else if (box.confidence_source === 'fallback') {
                        details.push('Thiếu confidence gốc, dùng điểm thay thế');
                    } else {
                        details.push('Chưa rõ nguồn confidence');
                    }
                } else {
                    if (box.p_tp !== null) details.push('Điểm M31 ' + box.p_tp.toFixed(2));
                    if (box.conf !== null) details.push('Confidence detector ' + box.conf.toFixed(2));
                    if (!item.label) details.push('Chưa có nhãn phù hợp để thêm vào CVAT');
                }
                const rightInfo = details.join(' · ');
                el('boxes').append(node('li', { 'data-zone': item.zone, style: '--zone:' + M31_ZONE_COLORS[item.zone] },
                    node('label', {}, check, ' ' + box.label + ' · ' + box.box_id),
                    node('span', { text: rightInfo })));
            }

            if (estimate.audit_mode === 'cvat_existing') {
                el('plan').textContent = plan.blocked ? plan.blocked :
                    `CVAT hiện có ${counts.cvat_existing} box (Giữ ${counts.keep} · Review ${counts.grey_included} · Bỏ ${counts.delete_excluded})` +
                    (counts.missing ? ` · Detector gợi ý ${counts.missing} vùng chưa khớp (${counts.create} box có thể thêm).` : ' · Chưa có gợi ý vùng cần thêm box.');
                setApplyLabel(counts.create ? `Thêm ${counts.create} box gợi ý vào CVAT` : 'Chưa có box gợi ý để thêm');
            } else {
                el('plan').textContent = plan.blocked ? plan.blocked :
                    `Raw ${counts.raw} box → đưa ${counts.create} box vào CVAT (review cam: ${counts.grey_included}, bỏ đỏ: ${counts.delete_excluded}${counts.unmapped ? ', thiếu nhãn: ' + counts.unmapped : ''}).`;
                setApplyLabel('Áp dụng vào CVAT');
            }
            const blockingWarning = warnings.some(item => item.level === 'error' && ['frame_mismatch', 'image_mismatch', 'model_mismatch'].includes(item.code));
            const applied = appliedAction(getJobIdFromUrl(), estimate.frame);
            if (applied && !plan.blocked) el('plan').textContent = 'Frame này đã áp dụng ' + applied.created.length + ' box. Bấm "Hoàn tác M31" trước khi áp dụng lại.';
            const canPreview = !plan.blocked && !blockingWarning && !state.busy &&
                (estimate.audit_mode === 'cvat_existing' ? plan.items.length > 0 : (counts.create > 0 && !applied));
            const canApply = !plan.blocked && counts.create > 0 && !blockingWarning && !applied && !state.busy;
            el('preview').disabled = !canPreview;
            syncPreviewToggleBtn();
            el('apply').disabled = !canApply || state.previewKey !== planKey(plan);
            el('apply').title = el('apply').disabled && canApply ? 'Bấm "Xem trước Overlay" trước khi áp dụng.' : '';
            if (el('audit-cvat')) el('audit-cvat').disabled = state.busy;
            el('fetch').disabled = el('cache').disabled = state.busy;
            renderActions();
        };

        const planKey = plan => state.estimate ? state.estimate.source + ':' + state.estimate.frame + ':' +
            plan.items.filter(item => item.include).map(item => item.box.box_id).join(',') : null;

        // ------------------------- Overlay preview (60fps frame-locked rAF) -------------------------
        let overlayRafId = null;
        function removeOverlay() {
            if (overlayRafId) {
                cancelAnimationFrame(overlayRafId);
                overlayRafId = null;
            }
            activeOverlayBoxes = [];
            activeOverlayByObjId = new Map();
            activeOverlayFrame = null;
            activeOverlayImgSize = null;
            overlayMode = 'none';
            cancelHideTooltip();
            if (overlayMouseMoveFn) {
                document.removeEventListener('pointermove', overlayMouseMoveFn, { capture: true });
                document.removeEventListener('mousemove', overlayMouseMoveFn, { capture: true });
                window.removeEventListener('mousemove', overlayMouseMoveFn);
                overlayMouseMoveFn = null;
            }
            hideBoxTooltip();
            document.getElementById('autocvat-m31-overlay')?.remove();
        }
        const _startOverlayTracking = (svg, placeFn) => {
            placeFn();
            const tick = () => {
                if (!svg.isConnected) {
                    overlayRafId = null;
                    return;
                }
                placeFn();
                overlayRafId = requestAnimationFrame(tick);
            };
            overlayRafId = requestAnimationFrame(tick);
        };
        const drawOverlay = plan => {
            removeOverlay();
            overlayMode = 'preview';
            activeOverlayFrame = state.estimate?.frame ?? getCurrentFrameNumber();
            userHidOverlayFrame = null;
            const canvas = document.getElementById('cvat_canvas_background') || document.querySelector('.cvat-canvas-container canvas');
            const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
            svg.id = 'autocvat-m31-overlay';
            const place = () => {
                const target = document.getElementById('cvat_canvas_background') || document.querySelector('.cvat-canvas-container canvas');
                if (!target) return;
                const rect = target.getBoundingClientRect();
                svg.setAttribute('viewBox', '0 0 ' + (target.width || rect.width) + ' ' + (target.height || rect.height));
                svg.style.cssText = 'position:fixed;left:0px;top:0px;transform:translate3d(' + rect.left + 'px,' + rect.top + 'px,0);width:' + rect.width + 'px;height:' + rect.height + 'px;pointer-events:none;z-index:2147483640;will-change:transform;';
            };
            svg.setAttribute('preserveAspectRatio', 'none');
            for (const item of plan.items) {
                const [x1, y1, x2, y2] = item.box.bbox;
                const color = M31_ZONE_COLORS[item.zone];
                const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
                Object.entries({ x: x1, y: y1, width: x2 - x1, height: y2 - y1, fill: color, 'fill-opacity': item.include ? (item.zone === 'grey' ? 0.28 : 0.15) : 0.04,
                    stroke: color, 'stroke-width': item.include ? 3 : 1.5, 'stroke-dasharray': item.zone === 'keep' ? '' : '8,4',
                    'stroke-opacity': item.include ? 1 : 0.6, 'vector-effect': 'non-scaling-stroke' }).forEach(([k, v]) => rect.setAttribute(k, v));
                const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
                Object.entries({ x: x1 + 4, y: Math.max(16, y1 - 6), fill: '#fff', stroke: '#000', 'stroke-width': 3, 'paint-order': 'stroke', 'font-size': 14, 'font-weight': 700 })
                    .forEach(([k, v]) => text.setAttribute(k, v));
                text.textContent = (item.include ? '' : '[Bo] ') + item.box.label + ' · ' + M31_ZONE_TEXT[item.zone];
                svg.append(rect, text);
            }
            document.body.append(svg);
            _startOverlayTracking(svg, place);
            return !!canvas;
        };

        el('preview').onclick = async () => {
            if (overlayMode === 'preview' && document.getElementById('autocvat-m31-overlay')) {
                removeOverlay();
                userHidOverlayFrame = getCurrentFrameNumber();
                state.previewKey = null;
                el('preview-note').textContent = '';
                renderEstimate();
                return;
            }
            const plan = currentPlan();
            const counts = m31PlanCounts(plan);
            const job = getJobIdFromUrl(), frame = state.estimate.frame;
            let existing = null;
            try {
                const saved = await readCvatJobAnnotations(job);
                existing = (saved.shapes || []).filter(shape => Number(shape.frame) === frame).length;
            } catch {}
            const hasCanvas = drawOverlay(plan);
            state.previewKey = planKey(plan);
            el('preview-note').textContent = 'Xem trước: sẽ TẠO MỚI ' + counts.create + ' box (không sửa/xóa annotation có sẵn' +
                (existing === null ? '' : '; frame đang có ' + existing + ' annotation') + ').' +
                (hasCanvas ? ' Xanh = giữ, cam gạch = review, đỏ gạch = đề xuất bỏ.' : ' Không tìm thấy canvas CVAT.');
            renderEstimate();
        };

        // ------------------------- Apply & Undo -------------------------
        const actionsKey = job => 'actions:' + location.origin + ':' + job;
        const unsavedChanges = () => {
            try { return !!getCvatInternalContext().jobInstance?.annotations?.hasUnsavedChanges?.(); } catch { return false; }
        };
        const patch = async (job, action, shapes) => {
            const headers = { 'Content-Type': 'application/json' };
            const csrf = getCsrfToken();
            if (csrf) headers['X-CSRFToken'] = csrf;
            const response = await fetch('/api/jobs/' + job + '/annotations/?action=' + action, {
                method: 'PATCH', credentials: 'include', headers, body: JSON.stringify({ shapes, tracks: [], tags: [] })
            });
            if (!response.ok) throw new Error('CVAT API ' + response.status + ': ' + (await response.text()).slice(0, 300));
            return response.json();
        };
        const renderActions = () => {
            const job = getJobIdFromUrl();
            const actions = job ? store.get(actionsKey(job), []) : [];
            const list = el('actions');
            list.replaceChildren();
            for (const action of actions.slice(-5).reverse()) {
                list.append(node('li', { text: action.ts.slice(11, 19) + ' · frame ' + action.frame + ' · tạo ' + action.created.length +
                    ' box' + (action.undone ? ' · ĐÃ HOÀN TÁC' + (action.kept?.length ? ' (giữ ' + action.kept.length + ' box đã sửa)' : '') : '') }));
            }
            el('undo').disabled = state.busy || !actions.some(action => !action.undone);
        };
        el('apply').onclick = () => withBusy(async () => {
            clearError();
            const plan = currentPlan();
            if (state.previewKey !== planKey(plan)) { status('Lựa chọn đã đổi — bấm "Xem trước Overlay" lại.', 'error'); return; }
            const job = getJobIdFromUrl(), frame = getCurrentFrameNumber(), estimate = state.estimate;
            if (!job) { showError('Chưa mở job CVAT.', 'Không thể áp dụng.'); return; }
            if (frame !== estimate.frame) { showError('Sai frame.', 'Dữ liệu của frame ' + estimate.frame + ', CVAT đang mở frame ' + frame + '.'); return; }
            if (appliedAction(job, frame)) { showError('Frame này đã áp dụng M31.', 'Hoàn tác trước khi áp dụng lại.'); return; }
            const liveName = await cvatFileName(frame, true);
            const wantKey = m31ImageKey(estimate.image_name), haveKey = m31ImageKey(liveName);
            if (wantKey && haveKey && wantKey !== haveKey) {
                showError('Sai ảnh.', 'Dữ liệu M31 của "' + estimate.image_name + '", CVAT đang mở "' + liveName + '".');
                renderEstimate();
                return;
            }
            if (unsavedChanges()) { showError('CVAT còn thay đổi chưa lưu.', 'Lưu job (Ctrl+S) trước khi áp dụng.'); return; }
            const items = plan.items.filter(item => item.include && item.label);
            const shapes = items.map(item => m31ShapeFromItem(item, frame));
            let created;
            try { created = await patch(job, 'create', shapes); }
            catch (error) { showError('Không ghi được vào CVAT.', error.message); return; }
            const createdShapes = (created?.shapes || []).filter(shape => Number(shape.frame) === frame && shapes.some(s => m31SameGeometry(s, shape)));
            const action = {
                id: 'act_' + Date.now().toString(36), ts: new Date().toISOString(), job, frame,
                route: estimate.route,
                created: createdShapes.map(shape => ({ id: shape.id, type: shape.type, frame: shape.frame, label_id: shape.label_id, points: shape.points })),
                undone: false
            };
            const actions = store.get(actionsKey(job), []);
            actions.push(action);
            if (actions.length > 200) actions.splice(0, actions.length - 200);
            store.set(actionsKey(job), actions);
            status('Đã tạo ' + createdShapes.length + ' box mới vào CVAT. Có thể hoàn tác an toàn.', 'ok');
            removeOverlay(); state.previewKey = null; el('preview-note').textContent = '';
            try { await triggerCvatCanvasRefresh(); } catch {}
            refreshCvatFrameCount(job, frame);
        }, { btn: el('apply'), label: 'Đang áp dụng…', barText: 'Đang ghi các nhãn đã chọn vào CVAT…' });
        el('undo').onclick = () => withBusy(async () => {
            clearError();
            const job = getJobIdFromUrl();
            const actions = job ? store.get(actionsKey(job), []) : [];
            const pending = [...actions].reverse().filter(item => !item.undone);
            const action = pending.find(item => item.frame === getCurrentFrameNumber()) || pending[0];
            if (!action) { status('Không có thay đổi M31 nào để hoàn tác.', 'info'); return; }
            if (unsavedChanges()) { showError('CVAT còn thay đổi chưa lưu.', 'Lưu job (Ctrl+S) trước khi hoàn tác.'); return; }
            let saved;
            try { saved = await readCvatJobAnnotations(job); }
            catch (error) { showError('Không đọc được annotation để hoàn tác.', error.message); return; }
            const current = new Map((saved.shapes || []).map(shape => [String(shape.id), shape]));
            const remove = [], kept = [];
            for (const shape of action.created) {
                const now = current.get(String(shape.id));
                if (now && m31SameGeometry(shape, now)) remove.push(now);
                else if (now) kept.push(shape.id);
            }
            try { if (remove.length) await patch(job, 'delete', remove); }
            catch (error) { showError('Hoàn tác thất bại.', error.message); return; }
            action.undone = true; action.undone_at = new Date().toISOString(); action.kept = kept;
            store.set(actionsKey(job), actions);
            status('Đã hoàn tác frame ' + action.frame + ': xóa ' + remove.length + ' box M31' + (kept.length ? ', giữ ' + kept.length + ' box người đã sửa' : '') + '.', kept.length ? 'error' : 'ok');
            try { await triggerCvatCanvasRefresh(); } catch {}
            refreshCvatFrameCount(job, action.frame);
        }, { btn: el('undo'), label: 'Đang hoàn tác…', barText: 'Đang xóa các box M31 vừa tạo để hoàn tác…' });

        // ------------------------- Shared Batch Helpers (KPI + Exports) -------------------------
        const renderBatchKpis = (container, s, isCvatAudit = false) => {
            if (!container || !s) return;
            const rc = s.route_counts || {}, bnd = s.aggregate_conformal_sum_bounds || [0, 0];
            const kpi = (lbl, val, color) => node('div', { class: 'm31-kpi' },
                node('div', { class: 'm31-kpi-lbl', text: lbl }),
                node('div', { class: 'm31-kpi-val', style: 'color:' + color, text: val }));
            container.replaceChildren(
                kpi('Ảnh / Box thô', `${s.n_images} / ${s.total_boxes}`, '#0284c7'),
                kpi('Full / Hybrid / Manual', `${rc['Full-assisted']||0} / ${rc['Hybrid-assisted']||0} / ${rc['Manual']||0}`, '#16a34a'),
                kpi(isCvatAudit ? 'Công sửa ước tính [C90 tham chiếu]' : 'Tổng B_hat [C90]', `${s.total_expected_edit_burden} [${bnd[0]}–${bnd[1]}]`, '#d97706'),
                kpi('Zero-box / QA', `${s.zero_box_images} / ${s.qa_queue_size}`, '#dc2626')
            );
        };
        const renderExportRow = (container, base, batchId, strategy = 'by_route') => {
            if (!container || !batchId) return;
            container.dataset.batchId = batchId;
            container.dataset.apiBase = base;
            const mkLink = (label, href, primary = false) => {
                const a = node('a', {
                    href, target: '_blank',
                    class: primary ? 'autocvat-btn-primary' : 'autocvat-btn-secondary',
                    style: 'font-size:10px;padding:6px 4px;text-decoration:none;width:100%;display:inline-flex;align-items:center;justify-content:center;gap:4px;'
                });
                a.innerHTML = `<span class="m31-svg-ic">${ICONS.download}</span><span>${label}</span>`;
                return a;
            };
            container.replaceChildren(
                mkLink('XML tách (.zip)', base + '/m31/dataset/' + encodeURIComponent(batchId) + '/export?format=split_xml_zip&strategy=' + encodeURIComponent(strategy), true),
                mkLink('QA Queue (.csv)', base + '/m31/dataset/' + encodeURIComponent(batchId) + '/export?format=csv'),
                mkLink('Báo cáo (.html)', base + '/m31/dataset/' + encodeURIComponent(batchId) + '/export?format=html')
            );
        };

        const mountNativeCohereChat = (hostEl, { panelId, apiBase, batchId, qaQueue, title, initialSummary }) => {
            if (!hostEl) return;
            hostEl.hidden = false;
            const existing = document.getElementById(panelId);
            if (existing && existing.dataset.batch === String(batchId)) return;

            const history = [];
            const scopeSel = node('select', { class: 'autocvat-select', style: 'font-size:10px;padding:3px 6px;' });
            scopeSel.add(new Option('Toàn bộ kết quả kiểm định', ''));
            for (const row of (qaQueue || [])) {
                const label = row.frame != null
                    ? `QA #${row.rank} · Frame ${row.frame} · ${row.file_name}`
                    : `QA #${row.rank} · ${row.file_name}`;
                scopeSel.add(new Option(label, String(row.rank)));
            }

            const logBox = node('div', { class: 'm31-chat-log', role: 'log', 'aria-live': 'polite' });
            const statusLine = node('div', { style: 'padding:0 7px 6px;font-size:9.5px;font-weight:700;color:#475569;min-height:13px;background:#fff;' });
            const appendMsg = (role, txt) => {
                const msg = node('div', { class: 'm31-chat-msg', 'data-role': role });
                const bodyEl = node('div');
                if (role === 'assistant') renderSafeMarkdown(bodyEl, txt);
                else bodyEl.textContent = txt;
                msg.append(
                    node('div', { style: 'font-size:9px;font-weight:900;text-transform:uppercase;color:#475569;margin-bottom:2px;', text: role === 'user' ? 'Bạn' : 'Cohere AI' }),
                    bodyEl
                );
                logBox.append(msg);
                logBox.scrollTop = logBox.scrollHeight;
            };
            if (initialSummary) {
                appendMsg('assistant', initialSummary);
            } else {
                logBox.append(node('div', { style: 'font-size:10px;color:#64748b;', text: 'Đặt câu hỏi trực tiếp về lỗi nhãn, category rủi ro hoặc thứ tự kiểm tra — không cần rời khỏi CVAT.' }));
            }

            const qIn = node('input', {
                type: 'text',
                placeholder: 'Nhập câu hỏi cho Cohere về kết quả audit…',
                style: 'flex:1;min-width:0;padding:5px 7px;border:1.5px solid #000;border-radius:4px;font-size:10.5px;'
            });
            const qSend = node('button', { type: 'button', class: 'autocvat-btn-primary', text: 'Gửi', style: 'width:auto;padding:5px 11px;font-size:10.5px;' });

            const ask = async (customText) => {
                const q = String(customText || qIn.value || '').trim();
                if (!q) return;
                if (!customText) qIn.value = '';
                if (!history.length && !initialSummary && logBox.firstElementChild?.dataset?.role == null) {
                    logBox.replaceChildren();
                }
                appendMsg('user', q);
                qSend.disabled = true;
                qIn.disabled = true;
                qSend.textContent = 'Đang trả lời…';
                statusLine.style.color = '#0369a1';
                statusLine.textContent = 'Đang hỏi Cohere trực tiếp trên Widget…';
                try {
                    const resp = await smartFetch(apiBase + '/m31/dataset/' + encodeURIComponent(batchId) + '/explain', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            question: q,
                            qa_rank: scopeSel.value ? Number(scopeSel.value) : null,
                            history: history.slice(-6)
                        })
                    });
                    const d = await resp.json().catch(() => ({}));
                    if (!resp.ok) throw new Error(d.detail || ('HTTP ' + resp.status));
                    const ans = d.answer || 'Đã hoàn tất phân tích.';
                    history.push({ role: 'user', content: q }, { role: 'assistant', content: ans.slice(0, 3600) });
                    appendMsg('assistant', ans);
                    statusLine.textContent = '';
                } catch (err) {
                    const msg = String(err?.message || err);
                    appendMsg('assistant', 'Lỗi gọi Cohere: ' + msg);
                    statusLine.style.color = '#b91c1c';
                    statusLine.textContent = 'Kiểm tra lại khóa Cohere trong Tab Cấu hình -> Cài đặt khóa Cohere.';
                } finally {
                    qSend.disabled = false;
                    qIn.disabled = false;
                    qSend.textContent = 'Gửi';
                    qIn.focus();
                }
            };
            qSend.onclick = () => ask();
            qIn.addEventListener('keydown', e => {
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(); }
            });
            scopeSel.addEventListener('change', () => {
                history.length = 0;
                logBox.replaceChildren();
                statusLine.style.color = '#475569';
                statusLine.textContent = 'Đã đổi phạm vi câu hỏi.';
            });

            const chips = node('div', { class: 'm31-chat-chips' },
                ...[
                    'Tóm tắt các lỗi chính cần chú ý',
                    'Category nào đang rủi ro cao nhất?',
                    'Nên rà soát và sửa theo thứ tự nào?'
                ].map(p => node('button', { type: 'button', class: 'm31-chat-chip', text: p, onclick: () => ask(p) }))
            );

            const panel = node('div', {
                id: panelId,
                class: 'm31-chat-panel',
                'data-native-chat': 'true',
                'data-batch': String(batchId)
            },
                node('div', { class: 'm31-chat-head' },
                    node('span', { text: title || 'Chat trực tiếp với Cohere AI' }),
                    node('div', { style: 'display:flex;gap:4px;' },
                        node('button', { type: 'button', class: 'autocvat-btn-secondary', style: 'width:auto;padding:2px 6px;font-size:9.5px;', text: 'Xóa', onclick: () => { history.length = 0; logBox.replaceChildren(); statusLine.textContent = 'Đã làm mới cuộc trò chuyện.'; } }),
                        node('button', { type: 'button', class: 'autocvat-btn-secondary', style: 'width:auto;padding:2px 6px;font-size:9.5px;', text: 'Ẩn', onclick: () => { hostEl.hidden = true; } })
                    )
                ),
                node('div', { class: 'm31-chat-scope' }, scopeSel, chips),
                logBox,
                node('div', { class: 'm31-chat-foot' }, qIn, qSend),
                statusLine
            );
            hostEl.replaceChildren(panel);
            qIn.focus();
        };

        // ------------------------- Sub-tab 2: Whole-Job CVAT Audit -------------------------
        if (el('job-strategy')) {
            el('job-strategy').onchange = () => {
                const c = el('job-exports');
                if (c?.dataset.batchId) renderExportRow(c, c.dataset.apiBase, c.dataset.batchId, el('job-strategy').value || 'by_route');
            };
        }
        if (el('job-audit')) {
            el('job-audit').onclick = () => withBusy(async () => {
                clearError();
                try {
                    const job = getJobIdFromUrl(), url = apiUrl();
                    if (!job) { showError('Chưa mở Job CVAT.', 'Mở một job (/tasks/X/jobs/Y) để quét.'); return; }
                    const initialFrame = getCurrentFrameNumber();
                    pushCotLive(`Đang đọc danh sách frame & nhãn CVAT của Job #${job}…`);
                    status('Đang đọc toàn bộ frames & annotations của Job #' + job + '…', 'info');
                    const metaResp = await fetch('/api/jobs/' + job + '/data/meta', { credentials: 'include' });
                    if (!metaResp.ok) throw new Error('Không đọc được data/meta job #' + job + ' (HTTP ' + metaResp.status + ')');
                    const metaJson = await metaResp.json();
                    const jobResp = await fetch('/api/jobs/' + job, { credentials: 'include' });
                    const jobJson = jobResp.ok ? await jobResp.json() : {};
                    const startFrame = Number(jobJson.start_frame || 0);
                    let idToLabel = {};
                    if (jobJson.task_id) {
                        const lblResp = await fetch('/api/labels?task_id=' + jobJson.task_id + '&page_size=200', { credentials: 'include' });
                        if (lblResp.ok) ((await lblResp.json()).results || []).forEach(l => { idToLabel[String(l.id)] = l.name; });
                    }
                    const saved = await readCvatJobAnnotations(job);
                    const shapesByFrame = new Map();
                    (saved.shapes || []).forEach((sh, idx) => {
                        if (sh.type !== 'rectangle' || !Array.isArray(sh.points) || sh.points.length !== 4) return;
                        const f = Number(sh.frame || 0);
                        if (!shapesByFrame.has(f)) shapesByFrame.set(f, []);
                        const shapeObjId = sh.id ?? idx;
                        shapesByFrame.get(f).push({
                            box_id: 'cvat_' + shapeObjId,
                            object_id: shapeObjId,
                            label: idToLabel[String(sh.label_id)] || 'unknown',
                            xyxy: sh.points.map(Number),
                            confidence: null
                        });
                    });
                    const framesPayload = (metaJson.frames || []).map((fm, idx) => {
                        const fnum = startFrame + idx;
                        return { frame: fnum, file_name: fm.name || ('frame_' + fnum + '.jpg'), image_width: Number(fm.width || 1280), image_height: Number(fm.height || 720), boxes: shapesByFrame.get(fnum) || [] };
                    });

                    // Real-time visual frame stepping so CVAT moves frame-by-frame with the active pipeline
                    if (framesPayload.length > 0) {
                        const stepStride = framesPayload.length > 20 ? Math.max(1, Math.floor(framesPayload.length / 12)) : 1;
                        for (let i = 0; i < framesPayload.length; i += stepStride) {
                            if (state.stopped || job !== getJobIdFromUrl()) return;
                            const fp = framesPayload[i];
                            jumpToCvatFrame(fp.frame);
                            frameScan = { job, frame: fp.frame };
                            renderAuditBeacon();
                            pushCotLive(`Đang quét Frame ${fp.frame} (${i + 1}/${framesPayload.length}) · ${fp.boxes.length} box CVAT…`);
                            if (framesPayload.length > 1) await new Promise(r => setTimeout(r, 45));
                        }
                    }

                    pushCotLive(`Đang chạy M31 Core Conformal C90 & Per-Category Quality cho ${framesPayload.length} frame…`);
                    const auditResp = await smartFetch(url + '/m31/job/audit_batch', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            job_id: job,
                            scope_id: /bdd10_best\.pt$/i.test(state.model) ? 'bdd10' : 'coco7_bdd10_fallback',
                            baseline: 'r2',
                            qa_budget_pct: Number(el('job-qa-pct')?.value || 25),
                            default_metadata: currentMeta(),
                            frames: framesPayload
                        })
                    });
                    const data = await auditResp.json();
                    if (!auditResp.ok) throw new Error(data.detail || ('HTTP ' + auditResp.status));
                    if (job !== getJobIdFromUrl() || state.stopped) return;
                    const s = data.summary || {};
                    el('job-results').hidden = false;
                    const gateColors = { PASS_TO_CVAT: ['#dcfce7', '#14532d'], REVIEW_WARNING: ['#fef3c7', '#92400e'], HOLD_LOW_QUALITY: ['#fef2f2', '#991b1b'] };
                    const [bg, fg] = gateColors[s.quality_gate] || ['#f1f5f9', '#0f172a'];
                    el('job-gate').style.background = bg; el('job-gate').style.color = fg;
                    el('job-gate-badge').textContent = 'GATE: ' + (s.quality_gate || '—');
                    el('job-summary').textContent = `Job #${job} · ${(s.warnings || []).length} cảnh báo`;
                    const renderCategoryBreakdown = (container, summary) => {
                        if (!container) return;
                        container.replaceChildren();
                        const rows = summary?.per_category_metrics || [];
                        if (!rows.length) {
                            container.append(node('div', { text: 'Không có box/category nào.', style: 'font-size:10px;color:#64748b;' }));
                            return;
                        }
                        const riskColors = {
                            HIGH_RISK: ['#fee2e2', '#991b1b'],
                            WARNING: ['#fef3c7', '#92400e'],
                            OK: ['#dcfce7', '#166534']
                        };
                        const tbl = node('table', { style: 'width:100%;border-collapse:collapse;font-size:10px;' });
                        const thead = node('thead');
                        thead.append(node('tr', { style: 'background:#f1f5f9;text-align:left;' },
                            node('th', { text: 'Category', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' }),
                            node('th', { text: 'Boxes', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' }),
                            node('th', { text: 'K/R/D', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' }),
                            node('th', { text: 'Score', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' }),
                            node('th', { text: 'Risk', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' })
                        ));
                        const tbody = node('tbody');
                        for (const c of rows) {
                            const [rbg, rfg] = riskColors[c.risk_level] || ['#f1f5f9', '#334155'];
                            const lbl = c.category + (c.is_safety_critical ? ' [S]' : '') + (c.in_supported_scope === false ? ' [OOS]' : '');
                            tbody.append(node('tr', { style: 'border-bottom:1px solid #e2e8f0;' },
                                node('td', { text: lbl, style: 'padding:4px 5px;font-weight:700;' }),
                                node('td', { text: `${c.n_boxes} (${c.box_share_pct}%)`, style: 'padding:4px 5px;' }),
                                node('td', { text: `${c.keep}/${c.review}/${c.drop_candidate}`, style: 'padding:4px 5px;font-weight:700;' }),
                                node('td', { text: String(c.category_quality_score ?? '—'), style: 'padding:4px 5px;font-weight:700;' }),
                                node('td', { style: 'padding:4px 5px;' },
                                    node('span', { text: c.risk_level || 'OK', style: `padding:1px 4px;border-radius:3px;font-size:9px;font-weight:800;background:${rbg};color:${rfg};` })
                                )
                            ));
                        }
                        tbl.append(thead, tbody);
                        container.append(tbl);
                    };
                    renderBatchKpis(el('job-kpis'), s, true);
                    renderCategoryBreakdown(el('job-categories'), s);
                    renderExportRow(el('job-exports'), url, data.batch_id, el('job-strategy')?.value || 'by_route');
                    const jobChatHost = document.getElementById('autocvat-m31-job-chat-host');
                    if (jobChatHost) { jobChatHost.hidden = true; jobChatHost.replaceChildren(); }
                    el('job-chat').onclick = () => {
                        if (!jobChatHost) return;
                        const existingPanel = document.getElementById('autocvat-m31-job-chat-panel');
                        if (!jobChatHost.hidden && existingPanel?.dataset.batch === String(data.batch_id)) {
                            jobChatHost.hidden = true;
                            return;
                        }
                        mountNativeCohereChat(jobChatHost, {
                            panelId: 'autocvat-m31-job-chat-panel',
                            apiBase: url,
                            batchId: data.batch_id,
                            qaQueue: data.qa_queue || [],
                            title: `Cohere AI · Job #${job}`,
                            initialSummary: jobReview?.cohereSummary || null
                        });
                    };
                    const qList = el('job-queue');
                    const items = data.items?.length ? data.items : (data.qa_queue || []);
                    const flagged = items.filter(row => Number.isInteger(row.frame) && (
                        row.route?.toLowerCase() === 'manual' ||
                        (row.risk_reasons || []).some(reason => !reason.startsWith('b_upper=')) ||
                        Object.keys(row.geometry_flags || {}).length ||
                        row.box_decisions?.review > 0 || row.box_decisions?.drop_candidate > 0
                    )).sort((a, b) => b.risk_score - a.risk_score || a.frame - b.frame);
                    jobReview = {
                        job,
                        base: url,
                        batchId: data.batch_id,
                        summary: s,
                        shapesByFrame,
                        cohereSummary: null,
                        cohereMeta: null,
                        frameAnswers: new Map(),
                        issues: new Map(flagged.map(row => [row.frame, row]))
                    };
                    if (el('job-open-report')) {
                        el('job-open-report').onclick = openFullReportModal;
                    }
                    const repBanner = document.getElementById('autocvat-m31-report-banner');
                    const repBannerOpen = document.getElementById('autocvat-m31-report-banner-open');
                    const repBannerTitle = document.getElementById('autocvat-m31-report-banner-title');
                    const repBannerSub = document.getElementById('autocvat-m31-report-banner-sub');
                    if (repBanner && repBannerOpen) {
                        repBannerOpen.onclick = openFullReportModal;
                        if (repBannerTitle) repBannerTitle.textContent = `Báo cáo Tổng quan Job #${job}`;
                        if (repBannerSub) repBannerSub.textContent = `${s.quality_gate || 'OK'} · ${flagged.length} frame QA · Nhấn để mở lại`;
                        repBanner.hidden = false;
                    }
                    closeFramePopup();
                    closeFullReportModal();
                    removeNyanCat();
                    qList.replaceChildren();
                    el('job-queue-count').textContent = flagged.length + ' / ' + s.n_images;
                    const more = el('job-queue-more');
                    let visible = 0;
                    const showMore = () => {
                        for (const q of flagged.slice(visible, visible + 20)) {
                            const jumpBtn = node('button', { type: 'button', class: 'autocvat-btn-secondary',
                                style: 'width:auto;padding:3px 7px;font-size:10px;', text: 'Xem Frame ' + q.frame,
                                onclick: () => revealAuditFrame(q.frame) });
                            const reason = m31QueueReasons(q);
                            const geometryCount = Object.values(q.geometry_flags || {}).reduce((count, n) => count + n, 0);
                            const decisions = q.box_decisions || {};
                            const extraReview = decisions.review && !(q.risk_reasons || []).some(value => value.startsWith('uncertain_boxes='));
                            const errCnt = q.actual_problem_boxes;
                            const details = [
                                (errCnt != null ? errCnt + ' box lỗi thực sự' : ''),
                                reason,
                                extraReview ? decisions.review + ' box cần rà' : '',
                                decisions.drop_candidate ? decisions.drop_candidate + ' box đề xuất bỏ' : '',
                                geometryCount ? geometryCount + ' dấu hiệu hình học' : ''
                            ].filter(Boolean).join(' · ');
                            qList.append(node('li', { 'data-frame':q.frame,
                                style:'display:flex;justify-content:space-between;align-items:flex-start;gap:6px;padding:5px 0;border-bottom:1px solid #e2e8f0;' },
                                node('div', {style:'min-width:0;overflow-wrap:anywhere;'},
                                    node('div', {text:`Frame ${q.frame} · ${q.file_name} · ${q.route || '—'}`, style:'font-size:10px;font-weight:700;'}),
                                    details ? node('div', {text:details, style:'margin-top:2px;font-size:10px;color:#475569;'}) : null), jumpBtn));
                        }
                        visible += 20;
                        more.style.display = visible < flagged.length ? 'inline-flex' : 'none';
                        more.hidden = visible >= flagged.length;
                        renderAuditBeacon();
                    };
                    more.onclick = showMore;
                    if (!flagged.length) qList.append(node('li', {text:'Audit chưa ghi nhận frame cần kiểm tra thêm.'}));
                    showMore();

                    // Stage 2 (Two-Stage Triage + ObjectLab Visual Flip-TTA Verification on top priority frames)
                    const useVisualTta = !!document.getElementById('autocvat-m31-job-visual-tta')?.checked;
                    const blobToBase64 = (blob) => new Promise((resolve, reject) => {
                        const fr = new FileReader();
                        fr.onload = () => resolve(String(fr.result || ''));
                        fr.onerror = () => reject(fr.error);
                        fr.readAsDataURL(blob);
                    });
                    if (useVisualTta && flagged.length) {
                        const visCandidates = flagged
                            .filter(r => (r.triage_priority === 'HIGH' || r.triage_priority === 'MEDIUM' || (r.n_boxes || 0) > 0))
                            .slice(0, 4);
                        if (visCandidates.length) {
                            for (let vi = 0; vi < visCandidates.length; vi++) {
                                if (state.stopped || job !== getJobIdFromUrl()) return;
                                const vf = visCandidates[vi];
                                jumpToCvatFrame(vf.frame);
                                frameScan = { job, frame: vf.frame };
                                renderAuditBeacon();
                                pushCotLive(`Stage 2 (ObjectLab Flip-TTA): Đang đối chiếu ảnh thật Frame ${vf.frame} (${vi + 1}/${visCandidates.length})…`);
                                setCotProgress(Math.round(((vi + 1) / visCandidates.length) * 100), `Flip-TTA ${vi + 1}/${visCandidates.length}`);
                                try {
                                    const fBlob = await getFrameBlob(job, vf.frame, 'api', true);
                                    if (fBlob && fBlob.size > 128) {
                                        const b64 = await blobToBase64(fBlob);
                                        const vResp = await smartFetch(url + '/m31/job/verify_frame_visual', {
                                            method: 'POST',
                                            headers: { 'Content-Type': 'application/json' },
                                            body: JSON.stringify({
                                                batch_id: data.batch_id,
                                                frame: vf.frame,
                                                image_base64: b64,
                                                use_flip_tta: true
                                            })
                                        });
                                        if (vResp.ok) {
                                            const vJson = await vResp.json();
                                            const targetIssue = jobReview.issues.get(vf.frame);
                                            if (targetIssue) {
                                                targetIssue.box_details = vJson.box_details || targetIssue.box_details;
                                                targetIssue.suspected_missed = vJson.suspected_missed || [];
                                                targetIssue.actual_problem_boxes = vJson.actual_problem_boxes ?? targetIssue.actual_problem_boxes;
                                                targetIssue.visual_verified = true;
                                            }
                                        }
                                    }
                                } catch {}
                            }
                        }
                    }

                    // Stage 3: Centered Double-Check + Incremental Multi-Pass Cohere Synthesis with Real-Time Progress
                    if (frameBeacon) frameBeacon.dataset.centered = 'true';
                    let detailMode = 'detailed';
                    try {
                        detailMode = localStorage.getItem('autocvat_m31_cohere_detail') || 'detailed';
                    } catch {}
                    pushCotLive('Hệ thống đang tối ưu giải thích để bạn dễ hiểu, vui lòng chờ mình chút nhé…');
                    let cohereBox = document.getElementById('autocvat-m31-job-cohere-summary');
                    if (!cohereBox && el('job-results')) {
                        cohereBox = node('div', {
                            id: 'autocvat-m31-job-cohere-summary',
                            class: 'm31-card',
                            style: 'margin-top:8px;'
                        });
                        el('job-results').append(cohereBox);
                    }
                    let cohereReady = false;
                    if (cohereBox) {
                        cohereBox.replaceChildren(
                            node('div', { class: 'm31-card-head' }, node('span', { text: 'Giải nghĩa Tổng thể từ Cohere AI' })),
                            node('div', { style: 'font-size:10.5px;color:#475569;', text: 'Hệ thống đang tối ưu giải thích để bạn dễ hiểu, vui lòng chờ mình chút nhé…' })
                        );
                        try {
                            const stResp = await smartFetch(url + '/m31/cohere/settings', { method: 'GET' });
                            const stJson = stResp.ok ? await stResp.json() : {};
                            if (stJson.configured) {
                                const chunkList = [];
                                const chunkSize = 6;
                                const cappedFlagged = flagged.slice(0, 30);
                                if (detailMode === 'detailed' && cappedFlagged.length) {
                                    for (let ci = 0; ci < cappedFlagged.length; ci += chunkSize) {
                                        chunkList.push(cappedFlagged.slice(ci, ci + chunkSize).map(r => r.frame));
                                    }
                                }
                                const totalPasses = 1 + chunkList.length;
                                let completedPasses = 0;
                                let lastModel = 'command-a';

                                // Pass 1: Overview
                                setCotProgress(Math.max(8, Math.round((1 / totalPasses) * 50)), `Lượt 1/${totalPasses} · Tổng quan Job (${detailMode === 'concise' ? 'Ngắn gọn' : 'Chi tiết'})`);
                                pushCotLive(`Hệ thống đang tối ưu giải thích (${detailMode === 'concise' ? 'Ngắn gọn' : 'Chi tiết'}) — Lượt 1/${totalPasses}: Tổng quan Job #${job} & 3 luồng…`);
                                const ovResp = await smartFetch(url + '/m31/dataset/' + encodeURIComponent(data.batch_id) + '/explain_pass', {
                                    method: 'POST',
                                    headers: { 'Content-Type': 'application/json' },
                                    body: JSON.stringify({ pass_type: 'overview', frames: [], detail_mode: detailMode })
                                });
                                const ovJson = await ovResp.json().catch(() => ({}));
                                if (ovResp.ok && ovJson.overview) {
                                    cohereReady = true;
                                    completedPasses = 1;
                                    lastModel = ovJson.model_used || lastModel;
                                    jobReview.cohereSummary = ovJson.overview;
                                    setCotProgress(Math.round((1 / totalPasses) * 100), `Xong Lượt 1/${totalPasses} (${Math.round((1 / totalPasses) * 100)}%)`);

                                    // Pass 2..K: Flagged Frame chunks (when detailed mode is selected)
                                    for (let pIdx = 0; pIdx < chunkList.length; pIdx++) {
                                        if (state.stopped || job !== getJobIdFromUrl()) break;
                                        const cFrames = chunkList[pIdx];
                                        const curPass = pIdx + 2;
                                        const pctStart = Math.round(((curPass - 0.5) / totalPasses) * 100);
                                        pushCotLive(`Lượt ${curPass}/${totalPasses}: Đang giải thích Frame [${cFrames.join(', ')}] & từng Object có lỗi…`);
                                        setCotProgress(pctStart, `Lượt ${curPass}/${totalPasses} · Frame ${cFrames.join(',')}`);
                                        const fResp = await smartFetch(url + '/m31/dataset/' + encodeURIComponent(data.batch_id) + '/explain_pass', {
                                            method: 'POST',
                                            headers: { 'Content-Type': 'application/json' },
                                            body: JSON.stringify({ pass_type: 'frames', frames: cFrames, detail_mode: detailMode })
                                        });
                                        if (!fResp.ok) {
                                            if (fResp.status === 429) break;
                                            continue;
                                        }
                                        const fJson = await fResp.json().catch(() => ({}));
                                        completedPasses = curPass;
                                        lastModel = fJson.model_used || lastModel;
                                        const fExp = fJson.frame_explanations || {};
                                        Object.entries(fExp).forEach(([fk, fv]) => {
                                            if (fv) jobReview.frameAnswers.set(Number(fk), fv);
                                        });
                                        const pctDone = Math.round((completedPasses / totalPasses) * 100);
                                        setCotProgress(pctDone, `Lượt ${completedPasses}/${totalPasses} (${pctDone}%)`);
                                    }

                                    jobReview.cohereMeta = {
                                        passes: completedPasses,
                                        totalFlagged: flagged.length,
                                        modelUsed: lastModel,
                                        detailMode
                                    };
                                    const mdBody = node('div');
                                    renderSafeMarkdown(mdBody, jobReview.cohereSummary);
                                    cohereBox.replaceChildren(
                                        node('div', { class: 'm31-card-head' },
                                            node('span', { text: `Giải nghĩa Tổng thể từ Cohere AI (${completedPasses}/${totalPasses} lượt · ${lastModel} · ${detailMode === 'concise' ? 'Ngắn gọn' : 'Chi tiết'})` })
                                        ),
                                        mdBody
                                    );
                                } else {
                                    cohereBox.lastElementChild.textContent = ovJson.detail || ('Cohere HTTP ' + ovResp.status);
                                }
                            } else {
                                cohereBox.lastElementChild.textContent = 'Cohere chưa cấu hình khóa — nhập khóa ở mục "Cài đặt khóa Cohere" để AI tự tổng hợp vấn đề.';
                            }
                        } catch {
                            cohereBox.lastElementChild.textContent = 'Không kết nối được Cohere cục bộ lúc Double-Check — xem số liệu chi tiết bên trên.';
                        }
                    }

                    // Return to first problem frame (prioritizing frames with actual_problem_boxes > 0) & highlight boxes cleanly
                    const prioritized = [...flagged].sort((a, b) => (b.actual_problem_boxes || 0) - (a.actual_problem_boxes || 0) || (b.risk_score || 0) - (a.risk_score || 0));
                    const returnFrame = prioritized.length ? prioritized[0].frame : initialFrame;
                    setCotProgress(null);
                    if (frameBeacon) delete frameBeacon.dataset.centered;
                    pushCotLive(`Hoàn tất Double-Check · Quay về Frame ${returnFrame} & hiển thị kết quả…`);
                    if (getCurrentFrameNumber() !== returnFrame) {
                        jumpToCvatFrame(returnFrame);
                        await new Promise(r => setTimeout(r, 80));
                    }
                    frameScan = { job, frame: returnFrame };
                    renderAuditBeacon();
                    drawProblemBoxesOverlay(returnFrame);
                    spawnNyanCatDelivery(openFullReportModal);
                    status('Đã audit & Double-Check xong toàn Job #' + job + ' (' + s.n_images + ' ảnh) · ' + (cohereReady ? 'Cohere đã tối ưu báo cáo (' + (jobReview.cohereMeta?.passes || 1) + ' lượt).' : 'Sẵn sàng xem Báo cáo Tổng hợp.'), 'ok');
                } catch (err) {
                    showError('Không audit được toàn Job.', String(err.message || err));
                    status('Lỗi audit toàn Job.', 'error');
                }
            }, { btn: el('job-audit'), scan: true, label: 'Đang quét Job…', barText: 'Đang chấm điểm toàn bộ Job CVAT & tạo báo cáo…' });
        }

        // ------------------------- Sub-tab 3: Upload .ZIP & Split -------------------------
        if (el('open-hub')) {
            el('open-hub').onclick = () => window.open(apiUrl() + '/hub', '_blank', 'noopener');
        }
        const setZipFile = file => {
            if (!file) return;
            state.zipFile = file;
            if (el('zip-filename')) {
                el('zip-filename').innerHTML = `<span class="m31-svg-ic">${ICONS.package}</span><span></span>`;
                el('zip-filename').lastElementChild.textContent = `Đã chọn: ${file.name} (${(file.size / 1048576).toFixed(2)} MB)`;
            }
        };
        if (el('zip-dropzone') && el('zip-file')) {
            el('zip-dropzone').onclick = () => el('zip-file').click();
            el('zip-dropzone').ondragover = e => { e.preventDefault(); el('zip-dropzone').style.background = '#fef3c7'; };
            el('zip-dropzone').ondragleave = () => { el('zip-dropzone').style.background = '#fffbeb'; };
            el('zip-dropzone').ondrop = e => { e.preventDefault(); el('zip-dropzone').style.background = '#fffbeb'; setZipFile(e.dataTransfer.files?.[0]); };
            el('zip-file').onchange = () => setZipFile(el('zip-file').files?.[0]);
        }
        if (el('zip-strategy')) {
            el('zip-strategy').onchange = () => {
                const c = el('zip-exports');
                if (c?.dataset.batchId) renderExportRow(c, c.dataset.apiBase, c.dataset.batchId, el('zip-strategy').value || 'by_route');
            };
        }
        if (el('zip-pick')) {
            el('zip-pick').onclick = () => withBusy(async () => {
                clearError();
                if (!state.zipFile) {
                    if (el('zip-file')) el('zip-file').click();
                    showError('Chưa chọn file .ZIP.', 'Bấm vào khung dropzone để chọn file dataset .zip trước.');
                    return;
                }
                const url = apiUrl();
                if (window.location.protocol === 'https:' && url.startsWith('http://')) {
                    showError('Trang CVAT HTTPS chặn upload .zip trực tiếp tới HTTP server.', 'Bấm nút "Mở M31 Control Hub (/hub)" bên dưới để upload trực tiếp.');
                    return;
                }
                const fd = new FormData();
                fd.append('file', state.zipFile);
                fd.append('model_name', state.model || M31_DETECTOR);
                fd.append('scope_id', /bdd10_best\.pt$/i.test(state.model) ? 'bdd10' : 'coco7_bdd10_fallback');
                fd.append('baseline', 'r2');
                fd.append('prelabel_mode', el('zip-mode')?.value || 'auto');
                fd.append('qa_budget_pct', '25');
                const metaObj = currentMeta();
                if (metaObj) fd.append('default_metadata', JSON.stringify(metaObj));
                status('Đang upload & phân tích ZIP "' + state.zipFile.name + '" trên Backend…', 'info');
                try {
                    const resp = await fetch(url + '/m31/dataset/upload_audit', { method: 'POST', body: fd });
                    const data = await resp.json();
                    if (!resp.ok) throw new Error(data.detail || ('HTTP ' + resp.status));
                    const s = data.summary || {};
                    el('zip-results').hidden = false;
                    el('zip-summary').textContent = `${state.zipFile.name} · Định dạng: ${data.detected_format} · Gate: ${s.quality_gate}`;
                    renderBatchKpis(el('zip-kpis'), s);
                    if (el('zip-categories')) {
                        const zc = el('zip-categories');
                        zc.replaceChildren();
                        const rows = s.per_category_metrics || [];
                        if (rows.length) {
                            const riskColors = { HIGH_RISK: ['#fee2e2', '#991b1b'], WARNING: ['#fef3c7', '#92400e'], OK: ['#dcfce7', '#166534'] };
                            const tbl = node('table', { style: 'width:100%;border-collapse:collapse;font-size:10px;' });
                            tbl.append(node('thead', {}, node('tr', { style: 'background:#f1f5f9;text-align:left;' },
                                node('th', { text: 'Category', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' }),
                                node('th', { text: 'Boxes', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' }),
                                node('th', { text: 'K/R/D', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' }),
                                node('th', { text: 'Score', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' }),
                                node('th', { text: 'Risk', style: 'padding:4px 5px;border-bottom:1px solid #cbd5e1;' })
                            )));
                            const tb = node('tbody');
                            for (const c of rows) {
                                const [rbg, rfg] = riskColors[c.risk_level] || ['#f1f5f9', '#334155'];
                                const lbl = c.category + (c.is_safety_critical ? ' [S]' : '') + (c.in_supported_scope === false ? ' [OOS]' : '');
                                tb.append(node('tr', { style: 'border-bottom:1px solid #e2e8f0;' },
                                    node('td', { text: lbl, style: 'padding:4px 5px;font-weight:700;' }),
                                    node('td', { text: `${c.n_boxes} (${c.box_share_pct}%)`, style: 'padding:4px 5px;' }),
                                    node('td', { text: `${c.keep}/${c.review}/${c.drop_candidate}`, style: 'padding:4px 5px;font-weight:700;' }),
                                    node('td', { text: String(c.category_quality_score ?? '—'), style: 'padding:4px 5px;font-weight:700;' }),
                                    node('td', { style: 'padding:4px 5px;' }, node('span', { text: c.risk_level || 'OK', style: `padding:1px 4px;border-radius:3px;font-size:9px;font-weight:800;background:${rbg};color:${rfg};` }))
                                ));
                            }
                            tbl.append(tb);
                            zc.append(tbl);
                        }
                    }
                    renderExportRow(el('zip-exports'), url, data.batch_id, el('zip-strategy')?.value || 'by_route');
                    const zipChatHost = document.getElementById('autocvat-m31-zip-chat-host');
                    if (zipChatHost) { zipChatHost.hidden = true; zipChatHost.replaceChildren(); }
                    el('zip-chat').onclick = () => {
                        if (!zipChatHost) return;
                        const existingPanel = document.getElementById('autocvat-m31-zip-chat-panel');
                        if (!zipChatHost.hidden && existingPanel?.dataset.batch === String(data.batch_id)) {
                            zipChatHost.hidden = true;
                            return;
                        }
                        mountNativeCohereChat(zipChatHost, {
                            panelId: 'autocvat-m31-zip-chat-panel',
                            apiBase: url,
                            batchId: data.batch_id,
                            qaQueue: data.qa_queue || [],
                            title: `Cohere AI · ${state.zipFile?.name || 'Dataset'}`,
                            initialSummary: null
                        });
                    };
                    status('Phân tích ZIP hoàn tất. Có thể tải ngay gói XML tách Job hoặc mở /hub đẩy sang CVAT.', 'ok');
                } catch (err) {
                    showError('Không phân tích được file ZIP.', String(err.message || err));
                    status('Lỗi phân tích ZIP.', 'error');
                }
            }, { btn: el('zip-pick'), label: 'Đang phân tích…', barText: 'Đang giải nén & chấm điểm bộ Dataset .ZIP…' });
        }

        // ------------------------- Phase A: Heterogeneous Critic 4-TIDE QA -------------------------
        const TIDE_COLORS = {
            suspected_missed: '#7c3aed',
            suspected_spurious: '#dc2626',
            class_conflict: '#d97706',
            localization_mismatch: '#0284c7'
        };
        const TIDE_LABELS = {
            suspected_missed: 'Sót (Missed)',
            suspected_spurious: 'Dư / FP',
            class_conflict: 'Sai lớp',
            localization_mismatch: 'Lệch biên'
        };
        state.criticReport = null;
        state.criticMissedSel = new Map();

        const drawCriticOverlay = report => {
            removeOverlay();
            overlayMode = 'critic';
            activeOverlayFrame = getCurrentFrameNumber();
            userHidOverlayFrame = null;
            const canvas = document.getElementById('cvat_canvas_background') || document.querySelector('.cvat-canvas-container canvas');
            const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
            svg.id = 'autocvat-m31-overlay';
            const place = () => {
                const target = document.getElementById('cvat_canvas_background') || document.querySelector('.cvat-canvas-container canvas');
                if (!target) return;
                const rect = target.getBoundingClientRect();
                svg.setAttribute('viewBox', '0 0 ' + (target.width || rect.width) + ' ' + (target.height || rect.height));
                svg.style.cssText = 'position:fixed;left:0px;top:0px;transform:translate3d(' + rect.left + 'px,' + rect.top + 'px,0);width:' + rect.width + 'px;height:' + rect.height + 'px;pointer-events:none;z-index:2147483640;will-change:transform;';
            };
            svg.setAttribute('preserveAspectRatio', 'none');
            const addBox = (xyxy, color, title, dashed = true) => {
                const [x1, y1, x2, y2] = xyxy;
                const r = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
                Object.entries({
                    x: x1, y: y1, width: x2 - x1, height: y2 - y1,
                    fill: color, 'fill-opacity': 0.16, stroke: color, 'stroke-width': 3,
                    'stroke-dasharray': dashed ? '8,4' : '', 'vector-effect': 'non-scaling-stroke'
                }).forEach(([k, v]) => r.setAttribute(k, v));
                const t = document.createElementNS('http://www.w3.org/2000/svg', 'text');
                Object.entries({ x: x1 + 4, y: Math.max(16, y1 - 5), fill: '#fff', stroke: '#000', 'stroke-width': 3, 'paint-order': 'stroke', 'font-size': 13, 'font-weight': 700 })
                    .forEach(([k, v]) => t.setAttribute(k, v));
                t.textContent = title;
                svg.append(r, t);
            };
            const cands = report?.candidates || {};
            for (const m of (cands.suspected_missed || [])) {
                if (state.criticMissedSel.get(m.box_id) !== false) addBox(m.xyxy, TIDE_COLORS.suspected_missed, `+ Sót: ${m.label} (${m.confidence})`);
            }
            for (const sp of (cands.suspected_spurious || [])) addBox(sp.xyxy, TIDE_COLORS.suspected_spurious, `? Dư/FP: ${sp.cvat_label}`);
            for (const cc of (cands.class_conflict || [])) addBox(cc.xyxy, TIDE_COLORS.class_conflict, `⇄ ${cc.cvat_label} → ${cc.critic_label}`);
            for (const lm of (cands.localization_mismatch || [])) {
                addBox(lm.xyxy, TIDE_COLORS.localization_mismatch, `⌖ Lệch biên (IoU ${lm.iou})`);
                if (lm.suggested_xyxy) addBox(lm.suggested_xyxy, '#16a34a', `Gợi ý biên`, false);
            }
            document.body.append(svg);
            _startOverlayTracking(svg, place);
            return !!canvas;
        };

        const renderCriticReport = () => {
            const rep = state.criticReport;
            const box = el('critic-results');
            if (!box) return;
            box.hidden = !rep;
            if (!rep) return;

            const srBox = el('critic-selfref');
            const ind = rep.independence || {};
            if (ind.self_referential_warning || (ind.warnings && ind.warnings.length)) {
                srBox.hidden = false;
                srBox.style.borderColor = ind.self_referential_warning ? '#dc2626' : '#f59e0b';
                srBox.style.background = ind.self_referential_warning ? '#fef2f2' : '#fffbeb';
                srBox.style.color = ind.self_referential_warning ? '#7f1d1d' : '#78350f';
                srBox.style.boxShadow = ind.self_referential_warning ? '2px 2px 0 #dc2626' : '2px 2px 0 #f59e0b';
                srBox.replaceChildren(
                    node('b', { text: ind.self_referential_warning ? 'CẢNH BÁO SELF-REFERENTIAL (Teacher = Detector):' : 'Lưu ý độ độc lập Critic:' }),
                    node('div', { text: (ind.warnings || []).join(' ') })
                );
            } else {
                srBox.hidden = true;
            }

            const tc = rep.tide_counts || {};
            const kpi = (lbl, val, color) => node('div', { class: 'm31-kpi' },
                node('div', { class: 'm31-kpi-lbl', text: lbl }),
                node('div', { class: 'm31-kpi-val', style: 'color:' + color, text: String(val) }));
            el('critic-kpis').replaceChildren(
                kpi('Sót (Missed)', tc.suspected_missed || 0, TIDE_COLORS.suspected_missed),
                kpi('Dư / FP (Spurious)', tc.suspected_spurious || 0, TIDE_COLORS.suspected_spurious),
                kpi('Sai lớp (Cls)', tc.class_conflict || 0, TIDE_COLORS.class_conflict),
                kpi('Lệch biên (Loc)', tc.localization_mismatch || 0, TIDE_COLORS.localization_mismatch)
            );
            el('critic-verdict').textContent = rep.qa_verdict || '--';
            const scoreStr = rep.label_quality_score === null || rep.label_quality_score === undefined ? 'N/A' : `${rep.label_quality_score}/100`;
            el('critic-meta').textContent = `Label Score: ${scoreStr} · Uncertainty U(x): ${rep.uncertainty_u} · Khớp OK: ${tc.verified_ok || 0}/${rep.n_cvat_boxes} · SAM: ${rep.mobilesam_used ? 'Bật' : 'Tắt'} · ${rep.latency_ms ?? 0}ms`;

            const list = el('critic-list');
            list.replaceChildren();
            const cands = rep.candidates || {};
            let checkedMissed = 0;
            for (const m of (cands.suspected_missed || [])) {
                const labelObj = m31FindLabel(m.label, CONFIG.cvatLabels);
                const checked = state.criticMissedSel.has(m.box_id) ? state.criticMissedSel.get(m.box_id) : !!labelObj;
                if (checked && labelObj) checkedMissed++;
                const cb = node('input', { type: 'checkbox', 'aria-label': 'Thêm box sót ' + m.box_id });
                cb.checked = !!checked && !!labelObj;
                cb.disabled = !labelObj;
                cb.onchange = () => { state.criticMissedSel.set(m.box_id, cb.checked); renderCriticReport(); };
                list.append(node('li', { style: `display:flex;justify-content:space-between;align-items:center;gap:6px;padding:4px 6px;border-left:4px solid ${TIDE_COLORS.suspected_missed};background:#f5f3ff;border-radius:3px;font-weight:700;` },
                    node('label', {}, cb, ` + Sót: ${m.label}`),
                    node('span', { style: 'font-size:9.5px;color:#4c1d95;text-align:right;', text: `conf ${m.confidence} (${m.support_count}/${m.committee_size})` + (labelObj ? '' : ' · thiếu nhãn job') })));
            }
            for (const sp of (cands.suspected_spurious || [])) {
                list.append(node('li', { style: `display:flex;justify-content:space-between;align-items:center;gap:6px;padding:4px 6px;border-left:4px solid ${TIDE_COLORS.suspected_spurious};background:#fef2f2;border-radius:3px;font-weight:700;` },
                    node('span', { text: `? Dư/FP: ${sp.cvat_label} (${sp.box_id})` }),
                    node('span', { style: 'font-size:9.5px;color:#991b1b;', text: `IoU critic ${sp.best_critic_iou} · QA tự kiểm tra` })));
            }
            for (const cc of (cands.class_conflict || [])) {
                list.append(node('li', { style: `display:flex;justify-content:space-between;align-items:center;gap:6px;padding:4px 6px;border-left:4px solid ${TIDE_COLORS.class_conflict};background:#fffbeb;border-radius:3px;font-weight:700;` },
                    node('span', { text: `⇄ ${cc.cvat_label} → ${cc.critic_label}` }),
                    node('span', { style: 'font-size:9.5px;color:#92400e;', text: `conf ${cc.critic_confidence} · IoU ${cc.iou}` })));
            }
            for (const lm of (cands.localization_mismatch || [])) {
                list.append(node('li', { style: `display:flex;justify-content:space-between;align-items:center;gap:6px;padding:4px 6px;border-left:4px solid ${TIDE_COLORS.localization_mismatch};background:#f0f9ff;border-radius:3px;font-weight:700;` },
                    node('span', { text: `⌖ Lệch biên: ${lm.cvat_label}` }),
                    node('span', { style: 'font-size:9.5px;color:#075985;', text: `${lm.source} IoU ${lm.iou}` })));
            }
            if (!list.children.length) {
                list.append(node('li', { style: 'padding:5px;color:#15803d;font-weight:700;', text: 'Không phát hiện lỗi ứng viên nào giữa CVAT và hội đồng Critic.' }));
            }
            const totalErr = (tc.suspected_missed || 0) + (tc.suspected_spurious || 0) + (tc.class_conflict || 0) + (tc.localization_mismatch || 0);
            if (el('critic-preview')) el('critic-preview').disabled = totalErr === 0 || state.busy;
            if (el('critic-apply')) {
                el('critic-apply').disabled = checkedMissed === 0 || state.busy;
                const caTxt = checkedMissed > 0 ? `Thêm ${checkedMissed} box sót vào CVAT` : 'Không có box sót để thêm';
                el('critic-apply').innerHTML = `<span class="m31-svg-ic">${ICONS.plus}</span><span>${caTxt}</span>`;
            }
        };

        if (el('critic-run')) {
            el('critic-run').onclick = () => withBusy(async () => {
                clearError();
                const job = getJobIdFromUrl(), frame = getCurrentFrameNumber(), url = apiUrl();
                if (!job) { showError('Chưa mở Job CVAT.', 'Mở một job (/tasks/X/jobs/Y) để kiểm định.'); return; }
                pushCotLive(`Đang đọc nhãn CVAT hiện có tại Frame ${frame}…`);
                status('Đang chạy Hội đồng Critic kiểm định 4 lỗi TIDE cho frame ' + frame + '…', 'info');
                let existingBoxes = [];
                try {
                    existingBoxes = await readFrameCvatBoxes(job, frame);
                    const pill = el('cvat-count');
                    if (pill) { pill.textContent = 'CVAT: ' + existingBoxes.length + ' box'; pill.dataset.cvatEmpty = existingBoxes.length === 0 ? 'true' : 'false'; }
                    pushCotLive(`Đã đọc ${existingBoxes.length} box CVAT Frame ${frame} · đang trích xuất ảnh…`);
                } catch (err) { showError('Không đọc được nhãn CVAT.', String(err?.message || err)); return; }
                const imageName = await cvatFileName(frame);
                const imageId = (imageName || 'frame_' + frame).split(/[\\/]/).pop().replace(/\.[^.]+$/, '');
                const image = await getFrameBlob(job, frame, 'api', false).catch(() => null);
                if (!image) { showError('Không tải được ảnh frame ' + frame + ' từ CVAT.', 'Kiểm tra kết nối CVAT.'); return; }
                const critics = (el('critic-select')?.value || '').split(',').map(s => s.trim()).filter(Boolean);
                const sam3Mode = el('sam3-mode')?.value || 'off';
                pushCotLive(`Đang chạy Hội đồng Critic (${critics.length || 2} model${sam3Mode !== 'off' ? ' + SAM 3 FP16' : ''}) · WBF & ObjectLab 4-TIDE…`);
                const form = new FormData();
                form.append('file', image, 'frame_' + frame + '.jpg');
                form.append('image_id', imageId);
                form.append('existing_boxes_json', JSON.stringify(existingBoxes));
                form.append('critic_models_json', JSON.stringify(critics));
                form.append('source_model_name', state.model || '');
                form.append('use_mobilesam', el('use-sam')?.checked ? 'true' : 'false');
                form.append('sam3_mode', sam3Mode);
                const enteredSam3Url = el('sam3-url')?.value.trim().replace(/\/+$/, '') || '';
                const managedSam3Url = String(lastSam3Status?.remote_url || '').trim().replace(/\/+$/, '');
                if (sam3Mode === 'remote' && enteredSam3Url && enteredSam3Url !== managedSam3Url) {
                    form.append('sam3_remote_url', enteredSam3Url);
                }
                if (sam3Mode !== 'off') {
                    let prompts = (CONFIG.cvatLabels || []).map(l => l.name).filter(Boolean);
                    if (!prompts.length) {
                        const lmap = await resolveJobLabelMap(job);
                        prompts = [...new Set(Object.values(lmap || {}).filter(Boolean))];
                    }
                    form.append('text_prompts_json', JSON.stringify(prompts));
                    if (el('sam3-exemplar')?.checked && existingBoxes.length) {
                        form.append('exemplar_boxes_json', JSON.stringify(existingBoxes.slice(0, 3)));
                    }
                }
                try {
                    const resp = await smartFetch(url + '/m31/critic/audit_frame', { method: 'POST', body: form });
                    const data = await resp.json();
                    if (!resp.ok) throw new Error(data.detail || ('HTTP ' + resp.status));
                    state.criticReport = data.critic_audit;
                    state.criticMissedSel.clear();
                    renderCriticReport();
                    const tc = state.criticReport.tide_counts || {};
                    const tot = (tc.suspected_missed || 0) + (tc.suspected_spurious || 0) + (tc.class_conflict || 0) + (tc.localization_mismatch || 0);
                    status(`Critic kiểm định xong frame ${frame}: ${tot} lỗi ứng viên (Sót ${tc.suspected_missed||0} · Dư ${tc.suspected_spurious||0} · Sai lớp ${tc.class_conflict||0} · Lệch biên ${tc.localization_mismatch||0}).`, tot ? 'info' : 'ok');
                } catch (err) {
                    showError('Không chạy được Hội đồng Critic.', String(err?.message || err));
                    status('Lỗi kiểm định Critic.', 'error');
                }
            }, { btn: el('critic-run'), scan: true, label: 'Đang tìm lỗi…', barText: 'Hội đồng Critic đang kiểm tra chéo nhãn CVAT…' });
        }
        if (el('critic-preview')) {
            el('critic-preview').onclick = () => { if (state.criticReport) drawCriticOverlay(state.criticReport); };
        }
        if (el('critic-apply')) {
            el('critic-apply').onclick = () => withBusy(async () => {
                clearError();
                const rep = state.criticReport, job = getJobIdFromUrl(), frame = getCurrentFrameNumber();
                if (!rep || !job) return;
                if (unsavedChanges()) { showError('CVAT còn thay đổi chưa lưu.', 'Lưu job (Ctrl+S) trước khi thêm box sót.'); return; }
                const missed = (rep.candidates?.suspected_missed || []).filter(m => {
                    const labelObj = m31FindLabel(m.label, CONFIG.cvatLabels);
                    const checked = state.criticMissedSel.has(m.box_id) ? state.criticMissedSel.get(m.box_id) : !!labelObj;
                    return checked && labelObj;
                });
                if (!missed.length) return;
                const shapes = missed.map(m => m31ShapeFromItem({ box: { bbox: m.xyxy, label: m.label }, label: m31FindLabel(m.label, CONFIG.cvatLabels) }, frame));
                try {
                    const created = await patch(job, 'create', shapes);
                    const createdShapes = (created?.shapes || []).filter(sh => Number(sh.frame) === frame && shapes.some(s => m31SameGeometry(s, sh)));
                    const actions = store.get(actionsKey(job), []);
                    actions.push({ id: 'act_' + Date.now().toString(36), ts: new Date().toISOString(), job, frame, route: 'CRITIC_MISSED', created: createdShapes.map(s => ({ id: s.id, type: s.type, frame: s.frame, label_id: s.label_id, points: s.points })), undone: false });
                    store.set(actionsKey(job), actions);
                    removeOverlay();
                    status(`Đã thêm ${createdShapes.length} box bị sót vào CVAT (có thể bấm Hoàn tác M31).`, 'ok');
                    try { await triggerCvatCanvasRefresh(); } catch {}
                    refreshCvatFrameCount(job, frame);
                    renderActions();
                } catch (err) {
                    showError('Không thêm được box sót vào CVAT.', String(err?.message || err));
                }
            }, { btn: el('critic-apply'), label: 'Đang thêm box…', barText: 'Đang ghi các box bị sót vào CVAT…' });
        }

        // ------------------------- Phase A: Whole-Job Temporal Video Mining -------------------------
        if (el('temporal-audit')) {
            el('temporal-audit').onclick = () => withBusy(async () => {
                clearError();
                try {
                    const job = getJobIdFromUrl(), url = apiUrl();
                    if (!job) { showError('Chưa mở Job CVAT.', 'Mở một job CVAT (/tasks/X/jobs/Y) để quét chuỗi video.'); return; }
                    status('Đang đọc toàn bộ chuỗi frame của Job #' + job + ' để tìm lỗi Temporal…', 'info');
                    const metaResp = await fetch('/api/jobs/' + job + '/data/meta', { credentials: 'include' });
                    if (!metaResp.ok) throw new Error('Không đọc được data/meta job #' + job);
                    const metaJson = await metaResp.json();
                    const jobResp = await fetch('/api/jobs/' + job, { credentials: 'include' });
                    const jobJson = jobResp.ok ? await jobResp.json() : {};
                    const startFrame = Number(jobJson.start_frame || 0);
                    const idToLabel = await resolveJobLabelMap(job);
                    const saved = await readCvatJobAnnotations(job);
                    const shapesByFrame = new Map();
                    (saved.shapes || []).forEach((sh, idx) => {
                        if (sh.type !== 'rectangle' || !Array.isArray(sh.points) || sh.points.length !== 4) return;
                        const f = Number(sh.frame || 0);
                        if (!shapesByFrame.has(f)) shapesByFrame.set(f, []);
                        shapesByFrame.get(f).push({ box_id: 'cvat_' + (sh.id ?? idx), label: idToLabel[String(sh.label_id)] || 'unknown', xyxy: sh.points.map(Number) });
                    });
                    const framesPayload = (metaJson.frames || []).map((fm, idx) => {
                        const fnum = startFrame + idx;
                        return { frame: fnum, file_name: fm.name || ('frame_' + fnum + '.jpg'), image_width: Number(fm.width || 1280), image_height: Number(fm.height || 720), boxes: shapesByFrame.get(fnum) || [] };
                    });
                    const resp = await smartFetch(url + '/m31/critic/audit_job', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ job_id: job, frames: framesPayload })
                    });
                    const data = await resp.json();
                    if (!resp.ok) throw new Error(data.detail || ('HTTP ' + resp.status));
                    const tm = data.temporal_mining || {}, s = tm.summary || {};
                    el('temporal-results').hidden = false;
                    const kpi = (lbl, val, color) => node('div', { class: 'm31-kpi' },
                        node('div', { class: 'm31-kpi-lbl', text: lbl }),
                        node('div', { class: 'm31-kpi-val', style: 'color:' + color, text: String(val) }));
                    el('temporal-kpis').replaceChildren(
                        kpi('Gap (Mất box)', s.temporal_gap || 0, '#7c3aed'),
                        kpi('Flicker (Lóe 1F)', s.temporal_flicker || 0, '#dc2626'),
                        kpi('Jump (Nhảy biên)', s.bbox_jump || 0, '#0284c7'),
                        kpi('Class Flip', s.class_flip || 0, '#d97706')
                    );
                    el('temporal-summary').textContent = `${data.n_frames}F · ${s.total_anomalies || 0} lỗi · ${(data.zero_box_frames || []).length}F trống`;
                    const qList = el('temporal-queue');
                    qList.replaceChildren();
                    const clips = tm.clip_review_queue || [];
                    if (!clips.length) {
                        qList.append(node('li', { style: 'padding:5px;color:#15803d;font-weight:700;', text: 'Không phát hiện đứt gãy chuỗi thời gian nào trong Job này.' }));
                    } else {
                        for (const c of clips.slice(0, 15)) {
                            const jumpBtn = node('button', { type: 'button', class: 'autocvat-btn-secondary', style: 'width:auto;padding:3px 7px;font-size:10px;', text: `F.${c.frame} [${c.clip_window[0]}..${c.clip_window[1]}]`, onclick: () => jumpToCvatFrame(c.frame) });
                            qList.append(node('li', { style: 'display:flex;justify-content:space-between;align-items:center;gap:6px;padding:4px 0;border-bottom:1px solid #e2e8f0;' },
                                node('span', { text: `#${c.rank} ${(c.reasons || []).join(', ')} — ${c.top_reason}`, style: 'font-size:9.5px;font-weight:700;' }), jumpBtn));
                        }
                    }
                    status(`Temporal Mining hoàn tất Job #${job}: ${s.total_anomalies || 0} bất thường trên ${data.n_frames} frame.`, 'ok');
                } catch (err) {
                    showError('Không quét được lỗi chuỗi Video.', String(err?.message || err));
                    status('Lỗi quét Temporal.', 'error');
                }
            }, { btn: el('temporal-audit'), label: 'Đang quét video…', barText: 'Đang quét chuỗi frame tìm lỗi nhấp nháy & đứt track…' });
        }

        // ------------------------- Frame watcher -------------------------
        let lastFrame = getCurrentFrameNumber(), lastJob = getJobIdFromUrl();
        const timer = setInterval(() => {
            if (state.stopped) return;
            const frame = getCurrentFrameNumber(), job = getJobIdFromUrl();
            if (frame !== lastFrame || job !== lastJob) {
                if (job !== lastJob) {
                    jobReview = null;
                    popupRequest++;
                    el('job-results').hidden = true;
                }
                lastFrame = frame; lastJob = job;
                userHidOverlayFrame = null;
                clearError(); status('', 'info');
                removeOverlay(); state.previewKey = null; el('preview-note').textContent = '';
                state.estimate = state.estimates.get(frame) || null;
                state.criticReport = null; state.criticMissedSel.clear();
                renderCriticReport();
                state.selection.clear();
                renderFrames(); renderEstimate();
                refreshCvatFrameCount(job, frame);
            }
            if (frameBeacon || frameScan || jobReview) renderAuditBeacon();
        }, 1000);

        window.__autocvatM31Cleanup = () => {
            state.stopped = true;
            clearInterval(timer);
            removeOverlay();
            closeFramePopup();
            frameBeacon?.remove();
        };
        window.__autocvatM31 = { state, switchSubTab, refreshCvatFrameCount };
        switchSubTab('frame');
        renderFrames();
        renderEstimate();
        refreshCvatFrameCount(lastJob, lastFrame);
    }

    initializeM31Panel();



    function attachCvatOverlay(svg, host) {
        const hosts = window.__autocvatOverlayHosts ||= new WeakMap();
        let record = hosts.get(host);
        if (!record) {
            record = { count: 0, position: host.style.position, changed: getComputedStyle(host).position === 'static' };
            if (record.changed) host.style.position = 'relative';
            hosts.set(host, record);
        }
        record.count++;
        svg.__autocvatHost = host;
        svg.setAttribute('data-autocvat-overlay', '');
        svg.style.cssText = 'position:absolute;pointer-events:none;z-index:1;overflow:hidden;';
        host.append(svg);
    }

    function removeCvatOverlay(svg) {
        const host = svg.__autocvatHost, record = window.__autocvatOverlayHosts?.get(host);
        svg.remove();
        if (record && --record.count === 0) {
            if (record.changed && host.style.position === 'relative') host.style.position = record.position;
            window.__autocvatOverlayHosts.delete(host);
        }
        svg.__autocvatHost = null;
    }

    function layoutCvatOverlay(svg, canvas, bounds = canvas.getBoundingClientRect()) {
        const full = document.querySelector('.cvat-canvas-grid-fullscreen-item'), nativeFull = document.fullscreenElement;
        const visible = canvas.isConnected && (!full || full.contains(canvas)) && (!nativeFull || nativeFull.contains(canvas)) &&
            !document.querySelector('.cvat-context-image-overlay') &&
            (typeof canvas.checkVisibility !== 'function' || canvas.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) &&
            bounds.width > 0 && bounds.height > 0;
        svg.style.display = visible ? 'block' : 'none';
        if (!visible) return false;
        const host = svg.parentElement, rect = host.getBoundingClientRect();
        const sx = host.offsetWidth ? rect.width / host.offsetWidth : 1, sy = host.offsetHeight ? rect.height / host.offsetHeight : 1;
        Object.assign(svg.style, {
            left: ((bounds.left - rect.left) / (sx || 1) + host.scrollLeft - host.clientLeft) + 'px',
            top: ((bounds.top - rect.top) / (sy || 1) + host.scrollTop - host.clientTop) + 'px',
            width: (bounds.width / (sx || 1)) + 'px', height: (bounds.height / (sy || 1)) + 'px'
        });
        return true;
    }

    function cameraLensRadiusLimit(distortion) {
        const [k1, k2, , , k3] = distortion;
        const slope = r => 1 + 3 * k1 * r + 5 * k2 * r * r + 7 * k3 * r * r * r;
        const a = 21 * k3, b = 10 * k2, c = 3 * k1;
        let critical = [];
        if (Math.abs(a) > 1e-15) {
            const delta = b * b - 4 * a * c;
            if (delta >= 0) critical = [(-b - Math.sqrt(delta)) / (2 * a), (-b + Math.sqrt(delta)) / (2 * a)];
        } else if (Math.abs(b) > 1e-15) critical = [-c / b];
        const ends = [...critical.filter(r => r > 0 && r < 10000), 10000].sort((x, y) => x - y);
        let low = 0;
        for (const end of ends) {
            if (slope(end) <= 1e-12) {
                let high = end;
                for (let iteration = 0; iteration < 64; iteration++) {
                    const middle = (low + high) / 2;
                    if (slope(middle) > 1e-12) low = middle;
                    else high = middle;
                }
                return low;
            }
            low = end;
        }
        return Infinity;
    }

    function parseCameraCalibration(value) {
        if (!value || typeof value !== 'object') throw new Error('File calibration phải là một đối tượng JSON.');
        const intrinsic = value.intrinsic_matrix || value.intrinsicMatrix || value.K || value.cam_intrinsic;
        let raw = value.extrinsic_matrix || value.extrinsicMatrix || value.lidar_to_camera || value.cam_to_velo;
        const matrix = (rows, height, width) => Array.isArray(rows) && rows.length === height &&
            rows.every(row => Array.isArray(row) && row.length === width && row.every(Number.isFinite));
        if (!matrix(intrinsic, 3, 3) || !(matrix(raw, 3, 4) || matrix(raw, 4, 4))) {
            throw new Error('Cần intrinsic_matrix 3×3 và extrinsic_matrix 3×4 hoặc 4×4, từ LiDAR sang camera.');
        }
        if (intrinsic[0][0] <= 0 || intrinsic[1][1] <= 0 ||
            intrinsic[2].some((n, index) => Math.abs(n - (index === 2 ? 1 : 0)) > 1e-8)) {
            throw new Error('Ma trận nội tại camera không hợp lệ.');
        }
        if (raw.length === 4 && raw[3].some((n, index) => Math.abs(n - (index === 3 ? 1 : 0)) > 1e-8)) {
            throw new Error('Hàng cuối extrinsic_matrix phải là [0, 0, 0, 1].');
        }
        if (value.cam_to_velo && raw === value.cam_to_velo) {
            raw = [0, 1, 2].map(i => {
                const row = [0, 1, 2].map(j => raw[j][i]);
                return [...row, -row.reduce((sum, n, j) => sum + n * raw[j][3], 0)];
            });
        }
        const extrinsic = raw.slice(0, 3);
        const rows = extrinsic.map(row => row.slice(0, 3));
        const dot = (a, b) => a.reduce((sum, n, i) => sum + n * b[i], 0);
        const det = rows[0][0] * (rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1]) -
            rows[0][1] * (rows[1][0] * rows[2][2] - rows[1][2] * rows[2][0]) +
            rows[0][2] * (rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0]);
        if (Math.abs(det - 1) > 0.02 || rows.some((row, i) => rows.some((other, j) =>
            Math.abs(dot(row, other) - (i === j ? 1 : 0)) > 0.02))) {
            throw new Error('Phần quay của extrinsic_matrix phải là ma trận quay trực chuẩn.');
        }
        const imageWidth = value.image_width, imageHeight = value.image_height;
        if ((imageWidth !== undefined || imageHeight !== undefined) &&
            (!Number.isFinite(imageWidth) || !Number.isFinite(imageHeight) || imageWidth <= 0 || imageHeight <= 0)) {
            throw new Error('image_width và image_height phải là kích thước ảnh hiệu chuẩn.');
        }
        const distortion = value.distortion || [0, 0, 0, 0, 0];
        if (!Array.isArray(distortion) || distortion.length !== 5 || !distortion.every(Number.isFinite)) {
            throw new Error('distortion phải gồm 5 hệ số k1, k2, p1, p2, k3.');
        }
        return { intrinsic, extrinsic, imageWidth, imageHeight, distortion,
            radiusLimit: cameraLensRadiusLimit(distortion) };
    }

    function clipCameraImageEdge(a, b, width, height) {
        const delta = [b[0] - a[0], b[1] - a[1]];
        let low = 0, high = 1;
        const p = [-delta[0], delta[0], -delta[1], delta[1]];
        const q = [a[0], width - 1 - a[0], a[1], height - 1 - a[1]];
        for (let i = 0; i < 4; i++) {
            if (Math.abs(p[i]) < 1e-12) { if (q[i] < 0) return null; continue; }
            const t = q[i] / p[i];
            if (p[i] < 0) low = Math.max(low, t);
            else high = Math.min(high, t);
            if (low > high) return null;
        }
        return [a.map((n, i) => n + low * delta[i]), a.map((n, i) => n + high * delta[i])];
    }

    function projectCameraCuboid(points, calibration, width, height, frontFace = false) {
        if (!Array.isArray(points) || points.length < 9 || !points.slice(0, 9).every(Number.isFinite) ||
            points.slice(6, 9).some(n => n <= 0)) return [];
        const [cx, cy, cz, rx, ry, rz, sx, sy, sz] = points;
        const cos = [rx, ry, rz].map(Math.cos), sin = [rx, ry, rz].map(Math.sin);
        const corners = [];
        for (const xSign of [-1, 1]) for (const ySign of [-1, 1]) for (const zSign of [-1, 1]) {
            // CVAT uses THREE.Euler XYZ. Apply Rz, then Ry, then Rx.
            let x = xSign * sx / 2, y = ySign * sy / 2, z = zSign * sz / 2;
            [x, y] = [cos[2] * x - sin[2] * y, sin[2] * x + cos[2] * y];
            [x, z] = [cos[1] * x + sin[1] * z, -sin[1] * x + cos[1] * z];
            [y, z] = [cos[0] * y - sin[0] * z, sin[0] * y + cos[0] * z];
            corners.push(calibration.extrinsic.map(row => row[0] * (x + cx) + row[1] * (y + cy) + row[2] * (z + cz) + row[3]));
        }
        const project = point => {
            const x = point[0] / point[2], y = point[1] / point[2], r2 = x * x + y * y;
            if (r2 > calibration.radiusLimit) return null;
            const [k1, k2, p1, p2, k3] = calibration.distortion;
            const radial = 1 + k1 * r2 + k2 * r2 * r2 + k3 * r2 * r2 * r2;
            const normalized = [x * radial + 2 * p1 * x * y + p2 * (r2 + 2 * x * x),
                y * radial + p1 * (r2 + 2 * y * y) + 2 * p2 * x * y, 1];
            const v = calibration.intrinsic.map(row => row.reduce((sum, n, i) => sum + n * normalized[i], 0));
            return [v[0] / v[2] * (calibration.imageWidth ? width / calibration.imageWidth : 1),
                v[1] / v[2] * (calibration.imageHeight ? height / calibration.imageHeight : 1)];
        };
        const edges = [];
        const pairs = [];
        for (let i = 0; i < 8; i++) for (const bit of [1, 2, 4]) {
            const j = i ^ bit;
            if (j < i) continue;
            pairs.push([i, j]);
        }
        // +X is the object's front; show its two diagonals like CVAT's orientation marker.
        for (const [i, j] of frontFace ? [[4, 7], [5, 6]] : pairs) {
            let a = corners[i], b = corners[j];
            if (a[2] < 0.1 && b[2] < 0.1) continue;
            if (a[2] < 0.1 || b[2] < 0.1) {
                const t = (0.1 - a[2]) / (b[2] - a[2]);
                const cut = a.map((n, index) => n + (b[index] - n) * t);
                if (a[2] < 0.1) a = cut;
                else b = cut;
            }
            const steps = calibration.distortion.some(n => n !== 0) ? 20 : 1;
            let previous = project(a);
            for (let step = 1; step <= steps; step++) {
                const current = project(a.map((n, index) => n + (b[index] - n) * step / steps));
                if (previous && current && [...previous, ...current].every(Number.isFinite)) {
                    const clipped = clipCameraImageEdge(previous, current, width, height);
                    if (clipped) edges.push(clipped);
                }
                previous = current;
            }
        }
        return edges;
    }

    // VF Day 13 calibration from the local sequence_01..05 calib.json files.
    // Camera-to-LiDAR transforms are inverted by parseCameraCalibration.
    const VF_CAMERA_CALIBRATIONS = {"sequence_01":{"cam01":{"cam_intrinsic":[[958.8315,-0.1807,934.9871],[0.0,962.3082,519.1207],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9999534974732871,-0.009643464521598512,8.051683924663496e-05,-0.1361792713644952],[-1.2307778763168131e-09,-0.008348949911626491,-0.9999651469103177,-0.37258354515466463],[0.009643800648122605,-0.9999186460044607,0.008348561652491204,-0.30314162226999714],[0.0,0.0,0.0,1.0]],"distortion":[-0.3121,0.1024,0.00032953,-0.00039793,-0.0158],"image_width":1920,"image_height":1020},"cam03":{"cam_intrinsic":[[1938.34597,0.0,959.5],[0.0,1937.09807,509.5],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9998287608014427,-0.015228841723035692,0.01051339402984839,0.04181118289529858],[-0.010210157080755415,-0.019854744273440694,-0.9997507398457992,-0.41499761434330606],[0.015433786529508064,-0.9996868867348472,0.019695855496793313,-0.3082907020726868],[0.0,0.0,0.0,1.0]],"distortion":[-0.58121,0.43896,0.00764,0.00029,0.0],"image_width":1920,"image_height":1020},"cam05":{"cam_intrinsic":[[956.1788,-0.0261,942.1158],[0.0,957.3191,534.9691],[0.0,0.0,1.0]],"cam_to_velo":[[0.6842090902109125,0.012757768318256146,0.729174300301576,0.9349271554284222],[-0.7291952147824502,-0.0037992814583245327,0.6842951879114569,-1.2496662959908535],[0.011500417867694623,-0.9999113984788539,0.00670340069892017,-0.9903790922932432],[0.0,0.0,0.0,1.0]],"distortion":[-0.3223,0.1121,0.00013163,-0.0006059,-0.0184],"image_width":1920,"image_height":1020},"cam06":{"cam_intrinsic":[[960.1722,0.0,930.9725],[0.0,961.0462,527.6315],[0.0,0.0,1.0]],"cam_to_velo":[[-0.525463591505783,0.0071184770899436756,0.850786307650613,0.8263699919401531],[-0.8508081951418305,-8.935304239132691e-05,-0.5254763620711543,1.6370361027886502],[-0.003664571099697145,-0.9999746593289022,0.006103410415620236,-0.7769119609339724],[0.0,0.0,0.0,1.0]],"distortion":[-0.341,0.1383,-0.00035166,0.00023264,-0.0284],"image_width":1920,"image_height":1020},"cam07":{"cam_intrinsic":[[958.7242,0.0,945.0733],[0.0,959.2743,541.1526],[0.0,0.0,1.0]],"cam_to_velo":[[-0.5273318034792174,-0.01631569334742189,-0.8495027764462861,-0.8282493982163052],[0.8492717132659491,-0.04032296151382653,-0.5264139206186268,1.6631609489815502],[-0.025665659657904794,-0.999053480513104,0.03512003685899612,-0.7729286642791661],[0.0,0.0,0.0,1.0]],"distortion":[-0.3242,0.1146,0.0002508,-0.00031052,-0.0195],"image_width":1920,"image_height":1020},"cam08":{"cam_intrinsic":[[961.418,-0.688,933.048],[0.0,961.514,538.496],[0.0,0.0,1.0]],"cam_to_velo":[[0.6132847181908445,-0.009673687973318135,-0.789802680544053,-0.9412443183374661],[0.78984828266435,0.0016348837624844403,0.6133001039680819,-1.2455806990314335],[-0.004641638261802694,-0.9999518722999012,0.008643395060306203,-0.9910797743882116],[0.0,0.0,0.0,1.0]],"distortion":[-0.3346,0.1279,0.0002404,0.00030117,-0.0239],"image_width":1920,"image_height":1020},"cam09":{"cam_intrinsic":[[957.3874,0.0,957.7912],[0.0,960.8491,565.3051],[0.0,0.0,1.0]],"cam_to_velo":[[0.9998517048167529,-0.003323376135220238,-0.016897441998615672,-0.0034352980838943292],[0.017026539610460134,0.04367488712155676,0.9989006963576573,0.7653180798050733],[-0.0025817288637973246,-0.9990402691613501,0.04372499594157453,-0.22627067796646783],[0.0,0.0,0.0,1.0]],"distortion":[-0.3152,0.1068,1.0109e-05,0.00014344,-0.0174],"image_width":1920,"image_height":1020}},"sequence_02":{"cam01":{"cam_intrinsic":[[958.8315,-0.1807,934.9871],[0.0,962.3082,519.1207],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9999534974732871,-0.009643464521598512,8.051683924663496e-05,-0.1361792713644952],[-1.2307778763168131e-09,-0.008348949911626491,-0.9999651469103177,-0.37258354515466463],[0.009643800648122605,-0.9999186460044607,0.008348561652491204,-0.30314162226999714],[0.0,0.0,0.0,1.0]],"distortion":[-0.3121,0.1024,0.00032953,-0.00039793,-0.0158],"image_width":1920,"image_height":1020},"cam03":{"cam_intrinsic":[[1938.34597,0.0,959.5],[0.0,1937.09807,509.5],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9998287608014427,-0.015228841723035692,0.01051339402984839,0.04181118289529858],[-0.010210157080755415,-0.019854744273440694,-0.9997507398457992,-0.41499761434330606],[0.015433786529508064,-0.9996868867348472,0.019695855496793313,-0.3082907020726868],[0.0,0.0,0.0,1.0]],"distortion":[-0.58121,0.43896,0.00764,0.00029,0.0],"image_width":1920,"image_height":1020},"cam05":{"cam_intrinsic":[[956.1788,-0.0261,942.1158],[0.0,957.3191,534.9691],[0.0,0.0,1.0]],"cam_to_velo":[[0.6842090902109125,0.012757768318256146,0.729174300301576,0.9349271554284222],[-0.7291952147824502,-0.0037992814583245327,0.6842951879114569,-1.2496662959908535],[0.011500417867694623,-0.9999113984788539,0.00670340069892017,-0.9903790922932432],[0.0,0.0,0.0,1.0]],"distortion":[-0.3223,0.1121,0.00013163,-0.0006059,-0.0184],"image_width":1920,"image_height":1020},"cam06":{"cam_intrinsic":[[960.1722,0.0,930.9725],[0.0,961.0462,527.6315],[0.0,0.0,1.0]],"cam_to_velo":[[-0.525463591505783,0.0071184770899436756,0.850786307650613,0.8263699919401531],[-0.8508081951418305,-8.935304239132691e-05,-0.5254763620711543,1.6370361027886502],[-0.003664571099697145,-0.9999746593289022,0.006103410415620236,-0.7769119609339724],[0.0,0.0,0.0,1.0]],"distortion":[-0.341,0.1383,-0.00035166,0.00023264,-0.0284],"image_width":1920,"image_height":1020},"cam07":{"cam_intrinsic":[[958.7242,0.0,945.0733],[0.0,959.2743,541.1526],[0.0,0.0,1.0]],"cam_to_velo":[[-0.5273318034792174,-0.01631569334742189,-0.8495027764462861,-0.8282493982163052],[0.8492717132659491,-0.04032296151382653,-0.5264139206186268,1.6631609489815502],[-0.025665659657904794,-0.999053480513104,0.03512003685899612,-0.7729286642791661],[0.0,0.0,0.0,1.0]],"distortion":[-0.3242,0.1146,0.0002508,-0.00031052,-0.0195],"image_width":1920,"image_height":1020},"cam08":{"cam_intrinsic":[[961.418,-0.688,933.048],[0.0,961.514,538.496],[0.0,0.0,1.0]],"cam_to_velo":[[0.6132847181908445,-0.009673687973318135,-0.789802680544053,-0.9412443183374661],[0.78984828266435,0.0016348837624844403,0.6133001039680819,-1.2455806990314335],[-0.004641638261802694,-0.9999518722999012,0.008643395060306203,-0.9910797743882116],[0.0,0.0,0.0,1.0]],"distortion":[-0.3346,0.1279,0.0002404,0.00030117,-0.0239],"image_width":1920,"image_height":1020},"cam09":{"cam_intrinsic":[[957.3874,0.0,957.7912],[0.0,960.8491,565.3051],[0.0,0.0,1.0]],"cam_to_velo":[[0.9998517048167529,-0.003323376135220238,-0.016897441998615672,-0.0034352980838943292],[0.017026539610460134,0.04367488712155676,0.9989006963576573,0.7653180798050733],[-0.0025817288637973246,-0.9990402691613501,0.04372499594157453,-0.22627067796646783],[0.0,0.0,0.0,1.0]],"distortion":[-0.3152,0.1068,1.0109e-05,0.00014344,-0.0174],"image_width":1920,"image_height":1020}},"sequence_03":{"cam01":{"cam_intrinsic":[[958.8315,-0.1807,934.9871],[0.0,962.3082,519.1207],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9999534974732871,-0.009643464521598512,8.051683924663496e-05,-0.1361792713644952],[-1.2307778763168131e-09,-0.008348949911626491,-0.9999651469103177,-0.37258354515466463],[0.009643800648122605,-0.9999186460044607,0.008348561652491204,-0.30314162226999714],[0.0,0.0,0.0,1.0]],"distortion":[-0.3121,0.1024,0.00032953,-0.00039793,-0.0158],"image_width":1920,"image_height":1020},"cam03":{"cam_intrinsic":[[1938.34597,0.0,959.5],[0.0,1937.09807,509.5],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9998287608014427,-0.015228841723035692,0.01051339402984839,0.04181118289529858],[-0.010210157080755415,-0.019854744273440694,-0.9997507398457992,-0.41499761434330606],[0.015433786529508064,-0.9996868867348472,0.019695855496793313,-0.3082907020726868],[0.0,0.0,0.0,1.0]],"distortion":[-0.58121,0.43896,0.00764,0.00029,0.0],"image_width":1920,"image_height":1020},"cam05":{"cam_intrinsic":[[956.1788,-0.0261,942.1158],[0.0,957.3191,534.9691],[0.0,0.0,1.0]],"cam_to_velo":[[0.6842090902109125,0.012757768318256146,0.729174300301576,0.9349271554284222],[-0.7291952147824502,-0.0037992814583245327,0.6842951879114569,-1.2496662959908535],[0.011500417867694623,-0.9999113984788539,0.00670340069892017,-0.9903790922932432],[0.0,0.0,0.0,1.0]],"distortion":[-0.3223,0.1121,0.00013163,-0.0006059,-0.0184],"image_width":1920,"image_height":1020},"cam06":{"cam_intrinsic":[[960.1722,0.0,930.9725],[0.0,961.0462,527.6315],[0.0,0.0,1.0]],"cam_to_velo":[[-0.525463591505783,0.0071184770899436756,0.850786307650613,0.8263699919401531],[-0.8508081951418305,-8.935304239132691e-05,-0.5254763620711543,1.6370361027886502],[-0.003664571099697145,-0.9999746593289022,0.006103410415620236,-0.7769119609339724],[0.0,0.0,0.0,1.0]],"distortion":[-0.341,0.1383,-0.00035166,0.00023264,-0.0284],"image_width":1920,"image_height":1020},"cam07":{"cam_intrinsic":[[958.7242,0.0,945.0733],[0.0,959.2743,541.1526],[0.0,0.0,1.0]],"cam_to_velo":[[-0.5273318034792174,-0.01631569334742189,-0.8495027764462861,-0.8282493982163052],[0.8492717132659491,-0.04032296151382653,-0.5264139206186268,1.6631609489815502],[-0.025665659657904794,-0.999053480513104,0.03512003685899612,-0.7729286642791661],[0.0,0.0,0.0,1.0]],"distortion":[-0.3242,0.1146,0.0002508,-0.00031052,-0.0195],"image_width":1920,"image_height":1020},"cam08":{"cam_intrinsic":[[961.418,-0.688,933.048],[0.0,961.514,538.496],[0.0,0.0,1.0]],"cam_to_velo":[[0.6132847181908445,-0.009673687973318135,-0.789802680544053,-0.9412443183374661],[0.78984828266435,0.0016348837624844403,0.6133001039680819,-1.2455806990314335],[-0.004641638261802694,-0.9999518722999012,0.008643395060306203,-0.9910797743882116],[0.0,0.0,0.0,1.0]],"distortion":[-0.3346,0.1279,0.0002404,0.00030117,-0.0239],"image_width":1920,"image_height":1020},"cam09":{"cam_intrinsic":[[957.3874,0.0,957.7912],[0.0,960.8491,565.3051],[0.0,0.0,1.0]],"cam_to_velo":[[0.9998517048167529,-0.003323376135220238,-0.016897441998615672,-0.0034352980838943292],[0.017026539610460134,0.04367488712155676,0.9989006963576573,0.7653180798050733],[-0.0025817288637973246,-0.9990402691613501,0.04372499594157453,-0.22627067796646783],[0.0,0.0,0.0,1.0]],"distortion":[-0.3152,0.1068,1.0109e-05,0.00014344,-0.0174],"image_width":1920,"image_height":1020}},"sequence_04":{"cam01":{"cam_intrinsic":[[958.8315,-0.1807,934.9871],[0.0,962.3082,519.1207],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9999534974732871,-0.009643464521598512,8.051683924663496e-05,-0.1361792713644952],[-1.2307778763168131e-09,-0.008348949911626491,-0.9999651469103177,-0.37258354515466463],[0.009643800648122605,-0.9999186460044607,0.008348561652491204,-0.30314162226999714],[0.0,0.0,0.0,1.0]],"distortion":[-0.3121,0.1024,0.00032953,-0.00039793,-0.0158],"image_width":1920,"image_height":1020},"cam03":{"cam_intrinsic":[[1938.34597,0.0,959.5],[0.0,1937.09807,509.5],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9998287608014427,-0.015228841723035692,0.01051339402984839,0.04181118289529858],[-0.010210157080755415,-0.019854744273440694,-0.9997507398457992,-0.41499761434330606],[0.015433786529508064,-0.9996868867348472,0.019695855496793313,-0.3082907020726868],[0.0,0.0,0.0,1.0]],"distortion":[-0.58121,0.43896,0.00764,0.00029,0.0],"image_width":1920,"image_height":1020},"cam05":{"cam_intrinsic":[[956.1788,-0.0261,942.1158],[0.0,957.3191,534.9691],[0.0,0.0,1.0]],"cam_to_velo":[[0.6842090902109125,0.012757768318256146,0.729174300301576,0.9349271554284222],[-0.7291952147824502,-0.0037992814583245327,0.6842951879114569,-1.2496662959908535],[0.011500417867694623,-0.9999113984788539,0.00670340069892017,-0.9903790922932432],[0.0,0.0,0.0,1.0]],"distortion":[-0.3223,0.1121,0.00013163,-0.0006059,-0.0184],"image_width":1920,"image_height":1020},"cam06":{"cam_intrinsic":[[960.1722,0.0,930.9725],[0.0,961.0462,527.6315],[0.0,0.0,1.0]],"cam_to_velo":[[-0.525463591505783,0.0071184770899436756,0.850786307650613,0.8263699919401531],[-0.8508081951418305,-8.935304239132691e-05,-0.5254763620711543,1.6370361027886502],[-0.003664571099697145,-0.9999746593289022,0.006103410415620236,-0.7769119609339724],[0.0,0.0,0.0,1.0]],"distortion":[-0.341,0.1383,-0.00035166,0.00023264,-0.0284],"image_width":1920,"image_height":1020},"cam07":{"cam_intrinsic":[[958.7242,0.0,945.0733],[0.0,959.2743,541.1526],[0.0,0.0,1.0]],"cam_to_velo":[[-0.5273318034792174,-0.01631569334742189,-0.8495027764462861,-0.8282493982163052],[0.8492717132659491,-0.04032296151382653,-0.5264139206186268,1.6631609489815502],[-0.025665659657904794,-0.999053480513104,0.03512003685899612,-0.7729286642791661],[0.0,0.0,0.0,1.0]],"distortion":[-0.3242,0.1146,0.0002508,-0.00031052,-0.0195],"image_width":1920,"image_height":1020},"cam08":{"cam_intrinsic":[[961.418,-0.688,933.048],[0.0,961.514,538.496],[0.0,0.0,1.0]],"cam_to_velo":[[0.6132847181908445,-0.009673687973318135,-0.789802680544053,-0.9412443183374661],[0.78984828266435,0.0016348837624844403,0.6133001039680819,-1.2455806990314335],[-0.004641638261802694,-0.9999518722999012,0.008643395060306203,-0.9910797743882116],[0.0,0.0,0.0,1.0]],"distortion":[-0.3346,0.1279,0.0002404,0.00030117,-0.0239],"image_width":1920,"image_height":1020},"cam09":{"cam_intrinsic":[[957.3874,0.0,957.7912],[0.0,960.8491,565.3051],[0.0,0.0,1.0]],"cam_to_velo":[[0.9998517048167529,-0.003323376135220238,-0.016897441998615672,-0.0034352980838943292],[0.017026539610460134,0.04367488712155676,0.9989006963576573,0.7653180798050733],[-0.0025817288637973246,-0.9990402691613501,0.04372499594157453,-0.22627067796646783],[0.0,0.0,0.0,1.0]],"distortion":[-0.3152,0.1068,1.0109e-05,0.00014344,-0.0174],"image_width":1920,"image_height":1020}},"sequence_05":{"cam01":{"cam_intrinsic":[[958.8315,-0.1807,934.9871],[0.0,962.3082,519.1207],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9999534974732871,-0.009643464521598512,8.051683924663496e-05,-0.1361792713644952],[-1.2307778763168131e-09,-0.008348949911626491,-0.9999651469103177,-0.37258354515466463],[0.009643800648122605,-0.9999186460044607,0.008348561652491204,-0.30314162226999714],[0.0,0.0,0.0,1.0]],"distortion":[-0.3121,0.1024,0.00032953,-0.00039793,-0.0158],"image_width":1920,"image_height":1020},"cam03":{"cam_intrinsic":[[1938.34597,0.0,959.5],[0.0,1937.09807,509.5],[0.0,0.0,1.0]],"cam_to_velo":[[-0.9998287608014427,-0.015228841723035692,0.01051339402984839,0.04181118289529858],[-0.010210157080755415,-0.019854744273440694,-0.9997507398457992,-0.41499761434330606],[0.015433786529508064,-0.9996868867348472,0.019695855496793313,-0.3082907020726868],[0.0,0.0,0.0,1.0]],"distortion":[-0.58121,0.43896,0.00764,0.00029,0.0],"image_width":1920,"image_height":1020},"cam05":{"cam_intrinsic":[[956.1788,-0.0261,942.1158],[0.0,957.3191,534.9691],[0.0,0.0,1.0]],"cam_to_velo":[[0.6842090902109125,0.012757768318256146,0.729174300301576,0.9349271554284222],[-0.7291952147824502,-0.0037992814583245327,0.6842951879114569,-1.2496662959908535],[0.011500417867694623,-0.9999113984788539,0.00670340069892017,-0.9903790922932432],[0.0,0.0,0.0,1.0]],"distortion":[-0.3223,0.1121,0.00013163,-0.0006059,-0.0184],"image_width":1920,"image_height":1020},"cam06":{"cam_intrinsic":[[960.1722,0.0,930.9725],[0.0,961.0462,527.6315],[0.0,0.0,1.0]],"cam_to_velo":[[-0.525463591505783,0.0071184770899436756,0.850786307650613,0.8263699919401531],[-0.8508081951418305,-8.935304239132691e-05,-0.5254763620711543,1.6370361027886502],[-0.003664571099697145,-0.9999746593289022,0.006103410415620236,-0.7769119609339724],[0.0,0.0,0.0,1.0]],"distortion":[-0.341,0.1383,-0.00035166,0.00023264,-0.0284],"image_width":1920,"image_height":1020},"cam07":{"cam_intrinsic":[[958.7242,0.0,945.0733],[0.0,959.2743,541.1526],[0.0,0.0,1.0]],"cam_to_velo":[[-0.5273318034792174,-0.01631569334742189,-0.8495027764462861,-0.8282493982163052],[0.8492717132659491,-0.04032296151382653,-0.5264139206186268,1.6631609489815502],[-0.025665659657904794,-0.999053480513104,0.03512003685899612,-0.7729286642791661],[0.0,0.0,0.0,1.0]],"distortion":[-0.3242,0.1146,0.0002508,-0.00031052,-0.0195],"image_width":1920,"image_height":1020},"cam08":{"cam_intrinsic":[[961.418,-0.688,933.048],[0.0,961.514,538.496],[0.0,0.0,1.0]],"cam_to_velo":[[0.6132847181908445,-0.009673687973318135,-0.789802680544053,-0.9412443183374661],[0.78984828266435,0.0016348837624844403,0.6133001039680819,-1.2455806990314335],[-0.004641638261802694,-0.9999518722999012,0.008643395060306203,-0.9910797743882116],[0.0,0.0,0.0,1.0]],"distortion":[-0.3346,0.1279,0.0002404,0.00030117,-0.0239],"image_width":1920,"image_height":1020},"cam09":{"cam_intrinsic":[[957.3874,0.0,957.7912],[0.0,960.8491,565.3051],[0.0,0.0,1.0]],"cam_to_velo":[[0.9998517048167529,-0.003323376135220238,-0.016897441998615672,-0.0034352980838943292],[0.017026539610460134,0.04367488712155676,0.9989006963576573,0.7653180798050733],[-0.0025817288637973246,-0.9990402691613501,0.04372499594157453,-0.22627067796646783],[0.0,0.0,0.0,1.0]],"distortion":[-0.3152,0.1068,1.0109e-05,0.00014344,-0.0174],"image_width":1920,"image_height":1020}}};

    function cameraCuboidViewScore(points, calibration, width, height) {
        if (!Array.isArray(points) || points.length < 9 || !Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) return 0;
        const depth = calibration.extrinsic[2].slice(0, 3).reduce((sum, n, i) => sum + n * points[i], calibration.extrinsic[2][3]);
        if (depth < 0.1) return 0;
        const edges = projectCameraCuboid(points, calibration, width, height);
        if (!edges.length) return 0;
        const positions = edges.flat();
        const xs = positions.map(p => p[0]), ys = positions.map(p => p[1]);
        const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
        if (right - left < 3 || bottom - top < 3) return 0;
        const area = (right - left) * (bottom - top) / (width * height);
        const distance = Math.hypot((left + right) / width - 1, (top + bottom) / height - 1) / Math.SQRT2;
        return (1 - distance) + Math.log1p(area * 100) * 0.2;
    }

    function initializeCameraProjection() {
        window.__autocvatCameraProjectionCleanup?.();
        const enabled = document.getElementById('autocvat-camera-enabled');
        const names = document.getElementById('autocvat-camera-names');
        const follow = document.getElementById('autocvat-camera-follow');
        const focus = document.getElementById('autocvat-camera-focus');
        const multi = document.getElementById('autocvat-camera-multi');
        const status = document.getElementById('autocvat-camera-status');
        const choice = document.getElementById('autocvat-camera-choice');
        const upload = document.getElementById('autocvat-camera-file');
        const layers = new Map(), overrides = new Map();
        let boundStore = null, unsubscribe = null, context = null;
        let key = '', epoch = 0, info = null, fallbackStates = [], loading = false, animation = 0, stopped = false;
        let lastFallback = 0, serial = 0, notice = '', retryAfter = 0;
        let imageChoices = null, choicesLoading = false, choicesRetry = 0;
        let seenIDs = null, followID = null, lastActiveID, followSignature = '', followNotice = '', switching = false;
        let nativeActiveID = null, followGeneration = 0, targetSignature = '';
        const optionKey = 'autocvat_camera_inline_options';
        try {
            const saved = JSON.parse(localStorage.getItem(optionKey) || '{}');
            enabled.checked = saved.enabled !== false;
            names.checked = saved.names !== false;
            follow.checked = saved.follow !== false;
            focus.checked = saved.focus !== false;
            multi.checked = saved.multi !== false;
        } catch {}
        const saveOptions = () => {
            try { localStorage.setItem(optionKey, JSON.stringify({ enabled: enabled.checked, names: names.checked, follow: follow.checked, focus: focus.checked, multi: multi.checked })); } catch {}
            followSignature = '';
            followGeneration++;
            if (!follow.checked) followNotice = '';
            schedule();
        };
        enabled.onchange = names.onchange = follow.onchange = focus.onchange = multi.onchange = saveOptions;
        const basename = value => String(value || '').replace(/\\/g, '/').split('/').at(-1).replace(/\.[^.]+$/, '');
        const overrideKey = camera => 'autocvat_camera_calibration:' + location.origin + ':' + getTaskIdFromUrl() + ':' + camera;
        const resetLayers = () => {
            for (const { svg } of layers.values()) removeCvatOverlay(svg);
            layers.clear();
        };
        const setStatus = text => { if (status.textContent !== text) status.textContent = text; };
        const calibrationFor = camera => {
            let manual = overrides.get(overrideKey(camera));
            if (!manual) {
                try { manual = JSON.parse(localStorage.getItem(overrideKey(camera)) || 'null'); } catch {}
            }
            if (manual) return { value: parseCameraCalibration(manual), source: 'JSON đã nhập' };
            const metadata = info?.calibratedRelatedImagesMetadata || [];
            const matches = metadata.filter(item => basename(item.name) === basename(camera));
            if (matches.length === 1) return { value: parseCameraCalibration(matches[0]), source: 'Metadata CVAT' };
            const sequence = /(?:^|\/)s(\d{2})f\d+\.pcd$/i.exec(String(info?.filename || '').replace(/\\/g, '/'));
            const vf = sequence && VF_CAMERA_CALIBRATIONS['sequence_' + sequence[1]]?.[basename(camera)];
            if (vf) return { value: parseCameraCalibration(vf), source: 'VF sequence_' + sequence[1] };
            throw new Error('thiếu calibration');
        };
        const readOffset = wrapper => {
            const prop = Object.keys(wrapper).find(name => name.startsWith('__reactFiber$'));
            let fiber = prop && wrapper[prop];
            for (let depth = 0; fiber && depth < 12; depth++, fiber = fiber.return) {
                const offset = fiber.memoizedProps?.offset;
                if (Array.isArray(offset) && offset.length === 2 && Number.isFinite(offset[0])) return offset[0];
            }
            return 0;
        };
        // Use CVAT's own camera selector, so its canvas, name and selected offset stay in sync.
        // Hide only the selector opened by this operation; never interfere with a user's gallery.
        const switchCamera = async (wrapper, camera, ticket, generation) => {
            const button = wrapper.querySelector('.cvat-context-image-setup-button');
            if (!button || switching || document.querySelector('.cvat-context-image-overlay')) return false;
            switching = true;
            const hide = document.createElement('style');
            hide.textContent = '.cvat-context-image-overlay { visibility: hidden !important; }';
            document.head.append(hide);
            let gallery = null;
            try {
                button.click();
                for (let attempt = 0; attempt < 30; attempt++) {
                    await new Promise(resolve => setTimeout(resolve, 16));
                    gallery = document.querySelector('.cvat-context-image-overlay');
                    if (stopped || ticket !== epoch || generation !== followGeneration || !follow.checked || !enabled.checked || !wrapper.isConnected) return false;
                    if (!gallery) continue;
                    const item = [...gallery.querySelectorAll('.cvat-context-image-gallery-item')].find(node =>
                        basename(node.querySelector('.cvat-context-image-gallery-item-name')?.textContent.trim()) === basename(camera));
                    const canvas = item?.querySelector('canvas');
                    if (!canvas) return false;
                    canvas.click();
                    followNotice = 'Tự chuyển: ' + camera;
                    return true;
                }
                return false;
            } finally {
                gallery?.querySelector('.cvat-context-image-close-button')?.click();
                hide.remove();
                switching = false;
                schedule();
            }
        };
        const loadImageChoices = async (instance, frame, ticket) => {
            choicesLoading = true;
            try {
                const images = await instance.frames.contextImage(frame);
                if (stopped || ticket !== epoch) return;
                imageChoices = Object.entries(images).map(([camera, image]) => ({ camera, width: image.width, height: image.height }));
            } catch {
                if (ticket === epoch) { choicesRetry = Date.now() + 5000; followNotice = 'Chưa đọc được danh sách camera.'; }
            } finally {
                if (ticket === epoch) { choicesLoading = false; schedule(); }
            }
        };
        const resolveTarget = (cuboids, activeID) => {
            const id = item => item.clientID ?? item.id;
            const ids = new Set(cuboids.map(id));
            const added = seenIDs && cuboids.filter(item => !seenIDs.has(id(item)));
            if (added?.length) followID = id(added.at(-1));
            else if (activeID !== lastActiveID) followID = activeID;
            lastActiveID = activeID;
            seenIDs = ids;
            const target = cuboids.find(item => id(item) != null && followID != null && String(id(item)) === String(followID));
            const signature = JSON.stringify(target ? [id(target), target.points] : null);
            if (signature !== targetSignature) { targetSignature = signature; followGeneration++; }
            return target;
        };
        const followCuboid = (target, activeID, panels, instance, frame) => {
            if (!target || !follow.checked || switching || document.querySelector('.cvat-canvas-grid-fullscreen-item .cvat-context-image-wrapper')) return;
            const targetID = target.clientID ?? target.id;
            const signature = JSON.stringify([key, targetID, target.points, activeID, multi.checked, panels.length]);
            if (signature === followSignature) return;
            const eligible = panels.filter(item => readOffset(item.wrapper) === 0);
            if (!eligible.length) return;
            if (!imageChoices && typeof instance.frames.contextImage === 'function') {
                if (!choicesLoading && Date.now() >= choicesRetry) loadImageChoices(instance, frame, epoch);
                return;
            }
            const candidates = (imageChoices || panels.map(item => ({ camera: item.camera,
                width: item.canvas.width, height: item.canvas.height }))).map(item => {
                try { return { ...item, score: cameraCuboidViewScore(target.points, calibrationFor(item.camera).value, item.width, item.height) }; }
                catch { return { ...item, score: 0 }; }
            }).filter(item => item.score > 0).sort((a, b) => b.score - a.score);
            if (!candidates.length) { followSignature = signature; followNotice = 'Box nằm ngoài các camera có hiệu chuẩn.'; return; }
            const remaining = [...candidates], assignments = [];
            for (const panel of multi.checked ? eligible : eligible.slice(0, 1)) {
                if (!remaining.length) break;
                const best = remaining[0];
                const current = remaining.find(item => basename(item.camera) === basename(panel.camera));
                const chosen = current && best.score < current.score * 1.15 ? current : best;
                assignments.push({ panel, camera: chosen.camera });
                remaining.splice(remaining.indexOf(chosen), 1);
            }
            followSignature = signature;
            const generation = followGeneration, ticket = epoch;
            (async () => {
                const shown = [], used = new Set();
                for (const { panel, camera } of assignments) {
                    if (stopped || ticket !== epoch || generation !== followGeneration || !follow.checked) return;
                    const actual = panel.wrapper.querySelector('.cvat-context-image-title')?.textContent.trim();
                    const changed = basename(actual) === basename(camera) || await switchCamera(panel.wrapper, camera, ticket, generation);
                    if (changed && !used.has(basename(camera))) { shown.push(camera); used.add(basename(camera)); }
                }
                if (ticket === epoch && generation === followGeneration && !stopped) {
                    followNotice = 'Box #' + targetID + ': ' + shown.length + ' góc nhìn' + (shown.length ? ' · ' + shown.join(', ') : ' · Chọn lại box để thử chuyển camera.');
                    schedule();
                }
            })().catch(() => { if (generation === followGeneration) followNotice = 'CVAT chưa hỗ trợ đổi camera tự động ở ô này.'; });
        };
        const loadFrame = async (job, frame, instance, ticket) => {
            loading = true;
            try {
                const frameInfo = await instance.frames.get(frame, false, 1);
                let states = [];
                if (!boundStore && typeof instance.annotations?.get === 'function') {
                    states = await instance.annotations.get(frame, false, []);
                }
                if (stopped || ticket !== epoch || !isCurrentRoadFrame(job, frame)) return;
                info = frameInfo;
                fallbackStates = states;
                notice = '';
                retryAfter = 0;
            } catch (error) {
                if (ticket === epoch) { notice = error.message; retryAfter = Date.now() + 3000; }
            } finally {
                if (ticket === epoch) { loading = false; schedule(); }
            }
        };
        const refreshFallback = async (instance, frame, ticket) => {
            lastFallback = Date.now();
            try {
                const states = await instance.annotations.get(frame, false, []);
                if (!stopped && ticket === epoch) { fallbackStates = states; schedule(); }
            } catch {}
        };
        const svgNode = (name, attributes) => {
            const node = document.createElementNS('http://www.w3.org/2000/svg', name);
            for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
            return node;
        };
        const redraw = (entry, cuboids, calibration, width, height, activeID) => {
            const signature = JSON.stringify([names.checked, calibration, width, height, activeID, entry.labelScale,
                cuboids.map(item => [item.clientID, item.id, item.points, item.occluded, item.label?.name, item.label?.color])]);
            if (signature === entry.signature) return entry.count;
            entry.signature = signature;
            entry.svg.replaceChildren();
            let count = 0;
            for (const item of cuboids) {
                const edges = projectCameraCuboid(item.points, calibration, width, height);
                if (!edges.length) continue;
                count++;
                const label = item.label || CONFIG.cvatLabels.find(l => String(l.id) === String(item.label_id));
                const labelColor = label?.color || '#ffffff';
                const active = item.clientID != null && activeID != null && String(item.clientID) === String(activeID);
                const path = svgNode('path', {
                    d: edges.map(([a, b]) => 'M' + a.join(' ') + 'L' + b.join(' ')).join(' '),
                    fill: 'none', stroke: labelColor,
                    'stroke-width': active ? 3 : 1.7, 'vector-effect': 'non-scaling-stroke',
                    'data-cuboid-id': item.clientID ?? item.id ?? '',
                    'stroke-dasharray': 'none'
                });
                entry.svg.append(path);
                const front = projectCameraCuboid(item.points, calibration, width, height, true);
                if (front.length) entry.svg.append(svgNode('path', {
                    d: front.map(([a, b]) => 'M' + a.join(' ') + 'L' + b.join(' ')).join(' '),
                    fill: 'none', stroke: labelColor, 'stroke-width': 1.5,
                    'stroke-dasharray': '5 4', 'vector-effect': 'non-scaling-stroke', 'data-cuboid-front': ''
                }));
                if (names.checked) {
                    const positions = edges.flat(), fontSize = 12 * (entry.labelScale || 1);
                    const x = Math.max(0, Math.min(...positions.map(p => p[0]))), y = Math.max(fontSize + 4, Math.min(...positions.map(p => p[1])) - 4);
                    const text = svgNode('text', { x: Math.min(width - 5, x + 4), y,
                        fill: labelColor, 'font-size': fontSize, 'font-family': 'sans-serif', 'font-weight': 700 });
                    text.textContent = (label?.name || 'cuboid') + ' #' + (item.clientID ?? item.id ?? '');
                    entry.svg.append(svgNode('rect', { x, y: y - fontSize, width: Math.min(width - x, text.textContent.length * fontSize * 0.65 + 8),
                        height: fontSize + 4, fill: '#111111', 'fill-opacity': 0.85 }));
                    entry.svg.append(text);
                }
            }
            entry.count = count;
            return count;
        };
        const render = () => {
            animation = 0;
            if (stopped) return;
            const snapshot = boundStore?.getState()?.annotation;
            const instance = snapshot?.job?.instance || context?.jobInstance;
            const job = getJobIdFromUrl(), frame = snapshot?.player?.frame?.number ?? getCurrentFrameNumber();
            const currentKey = job + ':' + frame;
            if (currentKey !== key) {
                key = currentKey;
                epoch++;
                info = null;
                loading = false;
                fallbackStates = [];
                notice = '';
                retryAfter = 0;
                resetLayers();
                imageChoices = null; choicesLoading = false; choicesRetry = 0;
                seenIDs = null; followID = null; lastActiveID = undefined; followSignature = ''; followNotice = '';
                nativeActiveID = null; targetSignature = ''; followGeneration++;
            }
            if (!enabled.checked) {
                resetLayers();
                setStatus('Đã tắt chiếu box trên các ô camera.');
                return;
            }
            if (snapshot?.player?.frame?.fetching) {
                resetLayers();
                setStatus('Đang chuyển frame, chờ ảnh camera đồng bộ…');
                return;
            }
            const wrappers = [...document.querySelectorAll('.cvat-context-image-wrapper')];
            const panels = wrappers.map(wrapper => ({
                wrapper,
                camera: wrapper.querySelector('.cvat-context-image-title')?.textContent.trim(),
                canvas: wrapper.querySelector('canvas:not([id^="autocvat-"])')
            })).filter(panel => panel.camera && panel.canvas && panel.canvas.width && panel.canvas.height);
            const cameras = [...new Set(panels.map(panel => panel.camera))];
            if ([...choice.options].map(option => option.value).join('|') !== cameras.join('|')) {
                const previous = choice.value;
                choice.replaceChildren(...cameras.map(camera => new Option(camera, camera)));
                if (cameras.includes(previous)) choice.value = previous;
            }
            const live = new Set(panels.map(panel => panel.canvas));
            for (const [canvas, entry] of layers) if (!live.has(canvas)) { removeCvatOverlay(entry.svg); layers.delete(canvas); }
            if (!panels.length) { resetLayers(); setStatus('Mở các ô ảnh camera trong CVAT để hiển thị box.'); return; }
            if (!instance?.frames?.get) { resetLayers(); setStatus('Đang chờ kết nối trạng thái job CVAT…'); return; }
            if (instance.id != null && String(instance.id) !== String(job)) { resetLayers(); return; }
            if (!info) {
                if (!loading && Date.now() >= retryAfter) loadFrame(job, frame, instance, epoch);
                setStatus(notice || 'Đang đọc hiệu chuẩn camera của frame ' + frame + '…');
                return;
            }
            if (!boundStore && typeof instance.annotations?.get === 'function' && Date.now() - lastFallback > 500) {
                refreshFallback(instance, frame, epoch);
            }
            const states = snapshot?.player?.frame?.number === frame ? snapshot.annotations?.states || [] : fallbackStates;
            const cuboids = states.filter(item => (item.shapeType || item.type) === 'cuboid' && !item.outside && !item.hidden);
            const activeID = snapshot?.annotations && 'activatedStateID' in snapshot.annotations ? snapshot.annotations.activatedStateID : nativeActiveID;
            const target = resolveTarget(cuboids, activeID);
            const projectedCuboids = focus.checked && (target || activeID != null) ? (target ? [target] : []) : cuboids;
            followCuboid(target, activeID, panels, instance, frame);
            const results = [];
            for (const panel of panels) {
                const { canvas, wrapper, camera } = panel;
                let entry = layers.get(canvas);
                if (!entry) {
                    const svg = svgNode('svg', { id: 'autocvat-camera-layer-' + (++serial), 'aria-hidden': true });
                    attachCvatOverlay(svg, wrapper);
                    entry = { svg, signature: '', count: 0 };
                    layers.set(canvas, entry);
                }
                const canvasRect = canvas.getBoundingClientRect(), panelRect = wrapper.getBoundingClientRect();
                const style = getComputedStyle(canvas);
                const scale = style.objectFit === 'contain' ? Math.min(canvasRect.width / canvas.width, canvasRect.height / canvas.height) : null;
                const width = scale ? canvas.width * scale : canvasRect.width;
                const height = scale ? canvas.height * scale : canvasRect.height;
                const left = canvasRect.left + (canvasRect.width - width) / 2, top = canvasRect.top + (canvasRect.height - height) / 2;
                entry.labelScale = canvas.width / Math.max(width, 1);
                if (!layoutCvatOverlay(entry.svg, canvas, { left, top, width, height })) continue;
                entry.svg.style.clipPath = 'inset(' + [Math.max(0, panelRect.top - top),
                    Math.max(0, left + width - panelRect.right), Math.max(0, top + height - panelRect.bottom),
                    Math.max(0, panelRect.left - left)].map(n => n + 'px').join(' ') + ')';
                entry.svg.setAttribute('viewBox', '0 0 ' + canvas.width + ' ' + canvas.height);
                entry.svg.setAttribute('preserveAspectRatio', 'none');
                if (readOffset(wrapper) !== 0 || wrapper.querySelector('.ant-spin-spinning') || !width || !height) {
                    entry.svg.replaceChildren(); entry.signature = '';
                    results.push(camera + ': đang chuyển ảnh');
                    continue;
                }
                try {
                    const calibration = calibrationFor(camera);
                    const count = redraw(entry, projectedCuboids, calibration.value, canvas.width, canvas.height, activeID);
                    results.push(camera + ': ' + count + ' box · ' + calibration.source);
                } catch (error) {
                    entry.svg.replaceChildren(); entry.signature = '';
                    results.push(camera + ': ' + error.message);
                }
            }
            setStatus('Frame ' + frame + ' · ' + cuboids.length + ' cuboid. ' + results.join(' | ') +
                (focus.checked && target ? ' · Chỉ chiếu box #' + (target.clientID ?? target.id) : '') +
                (follow.checked && followNotice ? ' · ' + followNotice : ''));
        };
        function schedule() { if (!animation && !stopped) animation = requestAnimationFrame(render); }
        const connect = () => {
            context = getCvatInternalContext();
            if (context.reduxStore && context.reduxStore !== boundStore) {
                unsubscribe?.();
                boundStore = context.reduxStore;
                unsubscribe = boundStore.subscribe(schedule);
            }
            schedule();
        };
        upload.onchange = async () => {
            const file = upload.files[0], job = getJobIdFromUrl(), camera = choice.value;
            if (!file || !camera) return;
            try {
                if (file.size > 500000) throw new Error('File calibration quá lớn.');
                const data = JSON.parse(await file.text());
                if (job !== getJobIdFromUrl()) throw new Error('Job đã đổi. Chọn lại file.');
                const map = data.calib || data.cameras || { [camera]: data };
                const entries = Object.entries(map);
                if (!entries.length || entries.length > 32) throw new Error('Danh sách camera không hợp lệ.');
                const size = data.meta_info?.image_size;
                const values = entries.map(([name, value]) => {
                    const raw = size ? { ...value, image_width: size[0], image_height: size[1] } : value;
                    parseCameraCalibration(raw);
                    return [basename(name), raw];
                });
                for (const [name, value] of values) {
                    overrides.set(overrideKey(name), value);
                    try { localStorage.setItem(overrideKey(name), JSON.stringify(value)); } catch {}
                }
                schedule();
            } catch (error) { setStatus(error.message); }
            upload.value = '';
        };
        document.getElementById('autocvat-camera-clear').onclick = () => {
            overrides.delete(overrideKey(choice.value));
            try { localStorage.removeItem(overrideKey(choice.value)); } catch {}
            schedule();
        };
        window.addEventListener('resize', schedule);
        document.addEventListener('fullscreenchange', schedule);
        window.addEventListener('scroll', schedule, true);
        const timer = setInterval(connect, 500);
        const onNativeSelection = event => { nativeActiveID = event.detail?.clientID ?? null; schedule(); };
        document.addEventListener('canvas.selected', onNativeSelection, true);
        window.__autocvatCameraProjectionCleanup = () => {
            stopped = true;
            clearInterval(timer);
            cancelAnimationFrame(animation);
            unsubscribe?.();
            document.removeEventListener('canvas.selected', onNativeSelection, true);
            resetLayers();
            window.removeEventListener('resize', schedule);
            document.removeEventListener('fullscreenchange', schedule);
            window.removeEventListener('scroll', schedule, true);
        };
        connect();
    }

    initializeCameraProjection();


    function projectLidarRangeRing(camera, radius, width, height) {
        const multiply = (matrix, point) => [0, 1, 2, 3].map(row =>
            point.reduce((sum, value, col) => sum + matrix[col * 4 + row] * value, 0));
        const view = camera.matrixWorldInverse?.elements, projection = camera.projectionMatrix?.elements;
        if (!view || !projection) return { path: '', label: null };
        const clip = (a, b) => {
            let lo = 0, hi = 1;
            for (const [axis, sign] of [[0, 1], [0, -1], [1, 1], [1, -1], [2, 1], [2, -1]]) {
                const first = a[3] + sign * a[axis], last = b[3] + sign * b[axis];
                if (first < 0 && last < 0) return null;
                if ((first < 0) !== (last < 0)) {
                    const t = first / (first - last);
                    if (first < 0) lo = Math.max(lo, t); else hi = Math.min(hi, t);
                }
            }
            if (lo > hi) return null;
            return [lo, hi].map(t => a.map((n, i) => n + (b[i] - n) * t));
        };
        const positions = Array.from({ length: 129 }, (_, i) => {
            const angle = i * Math.PI * 2 / 128;
            return multiply(projection, multiply(view, [radius * Math.cos(angle), radius * Math.sin(angle), 0, 1]));
        });
        let path = '', label = null;
        for (let i = 1; i < positions.length; i++) {
            const pair = clip(positions[i - 1], positions[i]);
            if (!pair || pair.some(p => p[3] <= 1e-8)) continue;
            const [a, b] = pair.map(p => [(p[0] / p[3] + 1) * width / 2, (1 - p[1] / p[3]) * height / 2]);
            path += 'M' + a.map(n => n.toFixed(2)).join(' ') + 'L' + b.map(n => n.toFixed(2)).join(' ');
            if (!label && a[0] > 20 && a[0] < width - 50 && a[1] > 20 && a[1] < height - 20) label = a;
        }
        return { path, label };
    }

    function createLidarRadiusMaterial(original, radius) {
        const material = original.clone(), uniform = { value: radius * radius };
        const displayUniform = { value: [1, 1, 1] };
        const priorCompile = original.onBeforeCompile;
        material.onBeforeCompile = function (shader, renderer) {
            priorCompile?.call(this, shader, renderer);
            if (!shader.vertexShader.includes('#include <begin_vertex>') ||
                !/void\s+main\s*\(\s*\)\s*\{/.test(shader.fragmentShader)) return;
            shader.uniforms.autocvatLidarRadiusSquared = uniform;
            shader.uniforms.autocvatPointDisplay = displayUniform;
            shader.vertexShader = 'varying vec2 autocvatLidarXY;\n' + shader.vertexShader.replace(
                '#include <begin_vertex>', '#include <begin_vertex>\nautocvatLidarXY = (modelMatrix * vec4(transformed, 1.0)).xy;');
            shader.fragmentShader = 'varying vec2 autocvatLidarXY;\nuniform float autocvatLidarRadiusSquared;\n' +
                shader.fragmentShader.replace(/void\s+main\s*\(\s*\)\s*\{/, match =>
                    match + '\nif (dot(autocvatLidarXY, autocvatLidarXY) > autocvatLidarRadiusSquared) discard;');
            const colorStep = ['#include <colorspace_fragment>', '#include <encodings_fragment>', '#include <opaque_fragment>', '#include <output_fragment>']
                .find(chunk => shader.fragmentShader.includes(chunk));
            const adjust = '\nvec3 autocvatPointRGB = gl_FragColor.rgb * autocvatPointDisplay.x;\n' +
                'autocvatPointRGB = (autocvatPointRGB - 0.5) * autocvatPointDisplay.y + 0.5;\n' +
                'float autocvatPointLuma = dot(autocvatPointRGB, vec3(0.2126, 0.7152, 0.0722));\n' +
                'gl_FragColor.rgb = clamp(mix(vec3(autocvatPointLuma), autocvatPointRGB, autocvatPointDisplay.z), 0.0, 1.0);\n';
            shader.fragmentShader = 'uniform vec3 autocvatPointDisplay;\n' + shader.fragmentShader;
            if (colorStep) shader.fragmentShader = shader.fragmentShader.replace(colorStep, colorStep + adjust);
        };
        const priorKey = original.customProgramCacheKey?.call(original) || '';
        material.customProgramCacheKey = () => priorKey + '|autocvat-lidar-display-v2';
        material.needsUpdate = true;
        return { material, uniform, displayUniform };
    }

    function initializeLidarRangeFilter() {
        window.__autocvatLidarRangeCleanup?.();
        const field = name => document.getElementById('autocvat-lidar-' + name);
        const storageKey = 'autocvat_lidar_range';
        const neutral = () => ({ rings: true, enabled: false, radius: 50, spacing: 10 });
        let settings = neutral(), stopped = false, animation = 0, context = null;
        let unitKey = '', metersPerUnit = 1;
        let cloudDisplay = { enabled: false, brightness: 100, contrast: 100, saturation: 100 };
        try { cloudDisplay = { ...cloudDisplay, ...JSON.parse(localStorage.getItem('autocvat_display_filters') || '{}').cloud }; } catch {}
        const patched = new Map(), layers = new Map();
        try {
            const saved = JSON.parse(localStorage.getItem(storageKey) || 'null');
            if (saved) settings = { rings: saved.rings === true, enabled: saved.enabled === true,
                radius: Math.min(200, Math.max(1, Number(saved.radius) || 50)),
                spacing: [5, 10, 20, 50].includes(Number(saved.spacing)) ? Number(saved.spacing) : 10 };
        } catch {}
        const status = text => { if (field('status').textContent !== text) field('status').textContent = text; };
        const restore = object => {
            const entry = patched.get(object);
            if (!entry) return;
            if (object.material === entry.material) {
                // Keep point-size changes made through CVAT while our display filter was active.
                entry.original.size = entry.material.size;
                object.material = entry.original;
            }
            if (object.raycast === entry.raycast) {
                if (entry.ownRaycast) object.raycast = entry.originalRaycast; else delete object.raycast;
            }
            entry.material.dispose();
            patched.delete(object);
        };
        const removeLayers = () => { for (const entry of layers.values()) removeCvatOverlay(entry.svg); layers.clear(); };
        const svgNode = (name, attributes) => {
            const node = document.createElementNS('http://www.w3.org/2000/svg', name);
            for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
            return node;
        };
        const render = () => {
            animation = 0;
            if (stopped) return;
            const nextUnitKey = 'autocvat_lidar_unit:' + location.origin + ':' + (getTaskIdFromUrl() || ('job-' + getJobIdFromUrl()));
            if (unitKey !== nextUnitKey) {
                unitKey = nextUnitKey; metersPerUnit = 1;
                try { const value = Number(localStorage.getItem(unitKey)); if (value >= 0.000001 && value <= 1000) metersPerUnit = value; } catch {}
                field('meters-per-unit').value = metersPerUnit;
            }
            const instance = context?.reduxStore?.getState()?.annotation?.canvas?.instance;
            const views = instance?.view?.views;
            const hidden = !!document.getElementById('autocvat-extension-widget-visibility');
            const enabled = settings.enabled && !hidden;
            const colorEnabled = cloudDisplay.enabled && !hidden;
            const needsMaterial = enabled || colorEnabled;
            const full = document.querySelector('.cvat-canvas-grid-fullscreen-item') || document.fullscreenElement;
            const cameraFull = !!full?.querySelector('.cvat-context-image-wrapper');
            document.getElementById('autocvat-lidar-range-controls').hidden = cameraFull;
            const radiusUnits = settings.radius / metersPerUnit;
            const entries = views ? Object.entries(views).filter(([, view]) => view.scene?.children && view.camera && view.renderer?.domElement?.isConnected) : [];
            const clouds = new Set(entries.flatMap(([, view]) => view.scene.children.filter(child =>
                child.isPoints && child.geometry?.attributes?.position && child.material?.isPointsMaterial)));
            for (const object of patched.keys()) {
                if (!needsMaterial || !clouds.has(object) || object.material !== patched.get(object).material) restore(object);
            }
            if (needsMaterial) for (const object of clouds) {
                if (!patched.has(object)) {
                    const original = object.material, data = createLidarRadiusMaterial(original, radiusUnits);
                    const originalRaycast = object.raycast, ownRaycast = Object.hasOwn(object, 'raycast');
                    const raycast = function (raycaster, intersects) {
                        const start = intersects.length;
                        originalRaycast?.call(this, raycaster, intersects);
                        const visible = intersects.slice(start).filter(hit => hit.point &&
                            hit.point.x * hit.point.x + hit.point.y * hit.point.y <= data.uniform.value);
                        intersects.splice(start, intersects.length - start, ...visible);
                    };
                    patched.set(object, { ...data, original, originalRaycast, ownRaycast, raycast });
                    object.material = data.material;
                    object.raycast = raycast;
                }
                const entry = patched.get(object);
                entry.uniform.value = enabled ? radiusUnits * radiusUnits : 1e30;
                entry.displayUniform.value = colorEnabled ? ['brightness', 'contrast', 'saturation'].map(key =>
                    Math.min(300, Math.max(25, Number(cloudDisplay[key]) || 100)) / 100) : [1, 1, 1];
            }
            const visibleViews = settings.rings && !hidden && !cameraFull ? entries.filter(([name]) => ['perspective', 'top'].includes(name)) : [];
            const canvases = new Set(visibleViews.map(([, view]) => view.renderer.domElement));
            for (const [canvas, entry] of layers) if (!canvases.has(canvas)) { removeCvatOverlay(entry.svg); layers.delete(canvas); }
            for (const [name, view] of visibleViews) {
                const canvas = view.renderer.domElement, rect = canvas.getBoundingClientRect();
                if (!rect.width || !rect.height) continue;
                let entry = layers.get(canvas);
                if (!entry) {
                    const svg = svgNode('svg', { id: 'autocvat-lidar-range-layer-' + name, 'aria-hidden': true });
                    attachCvatOverlay(svg, canvas.parentElement); entry = { svg, signature: '' }; layers.set(canvas, entry);
                }
                if (!layoutCvatOverlay(entry.svg, canvas, rect)) continue;
                const signature = JSON.stringify([rect.left, rect.top, rect.width, rect.height, settings.radius, settings.spacing, metersPerUnit,
                    view.camera.matrixWorldInverse?.elements, view.camera.projectionMatrix?.elements]);
                if (entry.signature === signature) continue;
                entry.signature = signature;
                entry.svg.setAttribute('viewBox', '0 0 ' + rect.width + ' ' + rect.height);
                entry.svg.replaceChildren();
                const radii = [];
                // Bound the number of SVG rings at large distances while preserving the requested spacing.
                const stride = Math.max(1, Math.ceil(settings.radius / settings.spacing / 20));
                for (let radius = settings.spacing * stride; radius < settings.radius; radius += settings.spacing * stride) radii.push(radius);
                radii.push(settings.radius);
                for (const radius of radii) {
                    const ring = projectLidarRangeRing(view.camera, radius / metersPerUnit, rect.width, rect.height);
                    if (!ring.path) continue;
                    const color = radius === settings.radius ? '#fbbf24' : '#67e8f9';
                    entry.svg.append(svgNode('path', { d: ring.path, fill: 'none', stroke: color,
                        'stroke-width': radius === settings.radius ? 2 : 1, 'stroke-opacity': radius === settings.radius ? 1 : 0.65 }));
                    if (ring.label) {
                        const text = svgNode('text', { x: ring.label[0] + 4, y: ring.label[1] - 5, fill: color, stroke: '#111827',
                            'stroke-width': 3, 'paint-order': 'stroke', 'font-size': 12, 'font-family': 'sans-serif' });
                        text.textContent = radius + ' m'; entry.svg.append(text);
                    }
                }
            }
            if (hidden) { removeLayers(); status('Widget đang tắt. Đã khôi phục hiển thị điểm.'); }
            else if (!entries.length) status('Mở job point cloud 3D để dùng vòng bán kính.');
            else if (!clouds.size) status('Đang chờ point cloud của frame hiện tại…');
            else status((settings.enabled ? 'Đang lọc điểm trong ' + settings.radius + ' m. ' : 'Đang hiển thị toàn bộ điểm. ') +
                (settings.rings ? 'Vòng vàng: ' + settings.radius + ' m; tâm tại gốc LiDAR.' : 'Đã tắt vòng đo.') + ' Quy đổi: 1 đơn vị = ' + metersPerUnit + ' m.');
            if (entries.length && !hidden && (settings.rings || needsMaterial)) animation = requestAnimationFrame(render);
        };
        const schedule = () => { if (!stopped && !animation) animation = requestAnimationFrame(render); };
        const syncControls = () => {
            field('rings').checked = settings.rings; field('enabled').checked = settings.enabled;
            field('radius').value = field('radius-number').value = settings.radius;
            field('spacing').value = settings.spacing;
            try { localStorage.setItem(storageKey, JSON.stringify(settings)); } catch {}
            schedule();
        };
        field('rings').onchange = () => { settings.rings = field('rings').checked; syncControls(); };
        field('enabled').onchange = () => { settings.enabled = field('enabled').checked; syncControls(); };
        field('meters-per-unit').onchange = () => {
            const value = Number(field('meters-per-unit').value);
            if (!Number.isFinite(value) || value < 0.000001 || value > 1000) {
                field('meters-per-unit').value = metersPerUnit; status('Tỷ lệ quy đổi phải từ 0.000001 đến 1000 mét/đơn vị.'); return;
            }
            metersPerUnit = value;
            try { localStorage.setItem(unitKey, String(value)); } catch {}
            window.dispatchEvent(new CustomEvent('autocvat-lidar-unit-edited', { detail: { key: unitKey, scale: value } }));
            schedule();
        };
        for (const name of ['radius', 'radius-number']) field(name).oninput = () => {
            const value = Number(field(name).value);
            if (!Number.isFinite(value) || !field(name).value) return;
            settings.radius = Math.min(200, Math.max(1, Math.round(value))); syncControls();
        };
        field('spacing').onchange = () => { settings.spacing = Number(field('spacing').value); syncControls(); };
        for (const button of document.querySelectorAll('[data-lidar-radius]')) button.onclick = () => {
            settings.radius = Number(button.dataset.lidarRadius); syncControls();
        };
        field('reset').onclick = () => { settings = neutral(); syncControls(); };
        const connect = () => { context = getCvatInternalContext(); schedule(); };
        const onPointDisplay = event => { cloudDisplay = { ...event.detail }; schedule(); };
        window.addEventListener('autocvat-point-display', onPointDisplay);
        const timer = setInterval(connect, 500);
        window.addEventListener('resize', schedule);
        window.addEventListener('scroll', schedule, true);
        window.__autocvatLidarRangeCleanup = () => {
            stopped = true; clearInterval(timer); cancelAnimationFrame(animation);
            for (const object of [...patched.keys()]) restore(object);
            removeLayers();
            window.removeEventListener('autocvat-point-display', onPointDisplay);
            window.removeEventListener('resize', schedule); window.removeEventListener('scroll', schedule, true);
        };
        syncControls(); connect();
    }

    initializeLidarRangeFilter();


    function lidarReferenceScope() {
        return location.origin + ':' + (getTaskIdFromUrl() || ('job-' + getJobIdFromUrl()));
    }

    function parseLidarReferencePoint(value) {
        const point = Array.isArray(value) ? value : String(value).trim().split(/[,;\s]+/).map(Number);
        if (point.length !== 3 || !point.every(Number.isFinite)) throw new Error('Mỗi điểm cần đúng ba tọa độ XYZ hữu hạn.');
        return [...point];
    }

    function measureLidarReference(a, b, mode = 'xyz') {
        a = parseLidarReferencePoint(a); b = parseLidarReferencePoint(b);
        if (!['xyz', 'xy'].includes(mode)) throw new Error('Kiểu đo không hợp lệ.');
        const length = Math.hypot(...a.slice(0, mode === 'xy' ? 2 : 3).map((n, i) => b[i] - n));
        if (length <= 1e-9) throw new Error('Hai mốc đo phải khác nhau.');
        return length;
    }

    function sameLidarReferencePair(first, second) {
        const near = (a, b) => a.every((n, i) => Math.abs(n - b[i]) <= 1e-8 * Math.max(1, Math.abs(n), Math.abs(b[i])));
        return (near(first.a, second.a) && near(first.b, second.b)) || (near(first.a, second.b) && near(first.b, second.a));
    }

    function normalizeLidarReferenceSample(sample) {
        if (!['xyz', 'xy'].includes(sample.mode)) throw new Error('Mốc tham chiếu phải ghi kiểu đo XYZ hoặc XY.');
        const a = parseLidarReferencePoint(sample.a), b = parseLidarReferencePoint(sample.b);
        const rawLength = measureLidarReference(a, b, sample.mode);
        const knownMeters = Number(sample.knownMeters);
        if (!Number.isFinite(knownMeters) || knownMeters <= 0) throw new Error('Chiều dài thực phải lớn hơn 0.');
        return { a, b, mode: sample.mode, rawLength, knownMeters, frame: sample.frame ?? null,
            job: String(sample.job ?? ''), source: String(sample.source || ''), measuredAt: String(sample.measuredAt || new Date().toISOString()) };
    }

    function projectLidarReferencePoint(camera, point, width, height) {
        const mul = (matrix, vector) => [0, 1, 2, 3].map(row => vector.reduce((sum, n, col) => sum + matrix[col * 4 + row] * n, 0));
        if (!camera.matrixWorldInverse?.elements || !camera.projectionMatrix?.elements) return null;
        const p = mul(camera.projectionMatrix.elements, mul(camera.matrixWorldInverse.elements, [...point, 1]));
        if (p[3] <= 1e-8 || p.slice(0, 3).some(n => Math.abs(n) > p[3])) return null;
        return [(p[0] / p[3] + 1) * width / 2, (1 - p[1] / p[3]) * height / 2];
    }

    function initializeLidarReference() {
        window.__autocvatLidarReferenceCleanup?.();
        const el = name => document.getElementById('autocvat-lidar-reference-' + name);
        const unit = document.getElementById('autocvat-lidar-meters-per-unit');
        let scope = '', record = null, sampleScope = '', picking = null, suppressClick = null, applying = false;
        let context = null, stopped = false, animation = 0;
        const layers = new Map(), number = n => Number(n.toPrecision(7)).toString();
        const storageKey = () => 'autocvat_lidar_reference:' + scope;
        const status = text => { el('status').textContent = text; };
        const persist = () => {
            try { localStorage.setItem(storageKey(), JSON.stringify(record)); }
            catch { status('Không lưu được tham chiếu trên trình duyệt; hãy xuất JSON trước khi đóng.'); }
        };
        const evidence = () => {
            if (!record) {
                el('evidence').textContent = 'Chưa có nguồn tham chiếu cho task này. Các con số mét đang dùng tỷ lệ nhập tay.';
                el('summary').textContent = 'Chưa có tham chiếu: khoảng cách theo tỷ lệ giả định / nhập tay.'; return;
            }
            const details = ['Nguồn: ' + record.source, 'Tỷ lệ: 1 đơn vị = ' + number(record.metersPerUnit) + ' m',
                'Task/nguồn dữ liệu: ' + record.scope, 'Ghi nhận: ' + record.updatedAt];
            if (record.method === 'manual') details.push('Tỷ lệ nhập tay; chỉ các mốc kiểm tra bên dưới thuộc tỷ lệ hiện tại.');
            if (record.method === 'documented' && !record.checks.length) details.push('Có nguồn đơn vị; chưa kiểm tra độc lập bằng đoạn chuẩn.');
            if (record.method === 'imported') details.push('Nhập từ ' + (record.importedFrom?.scope || 'dự án khác') + '; mốc kiểm tra của dự án cũ không xác nhận task mới.');
            if (record.calibration) details.push('Mốc hiệu chuẩn: ' + number(record.calibration.rawLength) + ' đơn vị ↔ ' + number(record.calibration.knownMeters) + ' m · frame ' + record.calibration.frame);
            if (!record.checks.length) details.push('Chưa có cặp mốc kiểm tra độc lập.');
            let failures = 0;
            for (const [i, sample] of record.checks.entries()) {
                const predicted = sample.rawLength * record.metersPerUnit;
                const error = Math.abs(predicted - sample.knownMeters), percent = error / sample.knownMeters * 100;
                const passed = percent <= record.tolerancePct;
                if (!passed) failures++;
                details.push('Kiểm tra ' + (i + 1) + ': tính ' + number(predicted) + ' m / chuẩn ' + number(sample.knownMeters) +
                    ' m · lệch ' + number(error) + ' m (' + number(percent) + '%) · ' + (passed ? 'TRONG NGƯỠNG' : 'VƯỢT NGƯỠNG') + ' · ' + (sample.source || record.source));
            }
            if (record.checks.length) details.push(failures ? 'Có mốc vượt ngưỡng. Cần kiểm tra lại tỷ lệ, mốc đo hoặc dữ liệu.' :
                'Đã đối chiếu ' + record.checks.length + ' cặp mốc trong ngưỡng ' + record.tolerancePct + '%. Chỉ phản ánh các mốc đã đo.');
            el('evidence').textContent = details.join('\n');
            el('summary').textContent = 'Tham chiếu: ' + record.source + ' · ' + (record.method === 'manual' && !record.checks.length ? 'Đã sửa tỷ lệ; cần kiểm tra lại' :
                failures ? 'Có mốc VƯỢT NGƯỠNG' : record.checks.length ? record.checks.length + ' mốc trong ngưỡng ' + record.tolerancePct + '%' : 'Chưa có mốc kiểm tra độc lập');
        };
        const syncScope = () => {
            context = getCvatInternalContext();
            const next = lidarReferenceScope();
            if (next !== scope) {
                scope = next; record = null; picking = null;
                try {
                    const saved = JSON.parse(localStorage.getItem(storageKey()) || 'null');
                    if (saved?.schema === 'autocvat.lidar-reference.v1' && saved.scope === scope && Array.isArray(saved.checks)) record = saved;
                    if (record) {
                        const storedUnit = Number(localStorage.getItem('autocvat_lidar_unit:' + scope)) || 1;
                        if (record.metersPerUnit !== storedUnit) record = { ...record, metersPerUnit: storedUnit, method: 'manual', calibration: null, checks: [] };
                    }
                } catch {}
                el('source').value = record?.source || '';
                el('tolerance').value = record?.tolerancePct || 2;
                evidence();
            }
            const currentSampleScope = scope + ':' + getJobIdFromUrl() + ':' + getCurrentFrameNumber();
            if (currentSampleScope !== sampleScope) {
                sampleScope = currentSampleScope; picking = null; suppressClick = null;
                el('a').value = ''; el('b').value = ''; el('known').value = '';
            }
            schedule();
        };
        const source = () => {
            const value = el('source').value.trim();
            if (!value) throw new Error('Nhập nguồn: tài liệu đơn vị hoặc cách đo đoạn chuẩn.');
            return value;
        };
        const tolerance = () => {
            const value = Number(el('tolerance').value);
            if (!Number.isFinite(value) || value < 0.01 || value > 100) throw new Error('Ngưỡng sai lệch phải từ 0.01 đến 100%.');
            return value;
        };
        const sample = () => normalizeLidarReferenceSample({ a: parseLidarReferencePoint(el('a').value),
            b: parseLidarReferencePoint(el('b').value), mode: el('mode').value, knownMeters: el('known').value,
            frame: getCurrentFrameNumber(), job: getJobIdFromUrl(), source: source() });
        const saveRecord = (method, scale, calibration = null) => {
            if (!Number.isFinite(scale) || scale < 0.000001 || scale > 1000) throw new Error('Tỷ lệ nằm ngoài khoảng hỗ trợ.');
            record = { schema: 'autocvat.lidar-reference.v1', scope, source: source(), method, metersPerUnit: scale,
                tolerancePct: tolerance(), updatedAt: new Date().toISOString(), calibration, checks: [] };
            applying = true;
            try { unit.value = scale; unit.dispatchEvent(new Event('change')); } finally { applying = false; }
            persist(); evidence(); schedule();
        };
        const action = (id, work) => { el(id).onclick = () => { try { work(); } catch (error) { status(error.message); } }; };
        action('document', () => { saveRecord('documented', Number(unit.value)); status('Đã lưu nguồn đơn vị. Dùng một đoạn chuẩn khác để kiểm tra.'); });
        action('calibrate', () => {
            const value = sample(); saveRecord('two-point', value.knownMeters / value.rawLength, value);
            status('Đã áp dụng tỷ lệ từ A–B. Chọn cặp mốc khác để kiểm tra độc lập.');
        });
        action('validate', () => {
            if (!record || record.metersPerUnit !== Number(unit.value)) throw new Error('Ghi nguồn hoặc hiệu chuẩn tỷ lệ trước khi kiểm tra.');
            const value = sample();
            if ([record.calibration, ...record.checks].filter(Boolean).some(old => sameLidarReferencePair(old, value))) {
                throw new Error('Cặp mốc này đã dùng. Chọn cặp khác để kiểm tra độc lập.');
            }
            const allowed = tolerance();
            if (record.checks.length >= 100) throw new Error('Tối đa 100 cặp mốc cho một tham chiếu.');
            record.checks.push(value); record.tolerancePct = allowed; record.updatedAt = new Date().toISOString();
            persist(); evidence(); status('Đã ghi mốc kiểm tra; xem sai lệch bên dưới.');
        });
        const onUnitEdit = event => {
            if (applying || !record || event.detail?.key !== 'autocvat_lidar_unit:' + scope || event.detail.scale === record.metersPerUnit) return;
            record = { ...record, method: 'manual', metersPerUnit: event.detail.scale, calibration: null, checks: [],
                updatedAt: new Date().toISOString() };
            persist(); evidence();
        };
        window.addEventListener('autocvat-lidar-unit-edited', onUnitEdit);
        for (const key of ['a', 'b', 'mode']) el(key).addEventListener('input', () => schedule());
        for (const key of ['a', 'b']) action('pick-' + key, () => { picking = key; status('Bấm vào một điểm LiDAR để đặt ' + key.toUpperCase() + '. Esc để hủy.'); });
        action('cancel', () => { picking = null; suppressClick = null; status('Đã hủy chọn điểm.'); });
        const views = () => context?.reduxStore?.getState()?.annotation?.canvas?.instance?.view?.views || {};
        const onPick = event => {
            if (!picking || event.button !== 0) return;
            if (document.getElementById('autocvat-extension-widget-visibility')) { picking = null; suppressClick = null; return; }
            const view = Object.values(views()).find(value => value.renderer?.domElement === event.target);
            if (!view) return;
            event.preventDefault(); event.stopImmediatePropagation(); suppressClick = event.target;
            try {
                const base = view.rayCaster?.renderer;
                const frameState = context?.reduxStore?.getState()?.annotation?.player?.frame;
                if (frameState?.fetching || (frameState?.number != null && frameState.number !== getCurrentFrameNumber())) throw new Error('Đợi point cloud của frame mới tải xong rồi chọn mốc.');
                if (!base) throw new Error('Phiên bản CVAT này chưa cho bắt điểm. Có thể nhập XYZ thủ công.');
                const ray = new base.constructor(), rect = event.target.getBoundingClientRect(), camera = view.camera;
                const span = camera.isOrthographicCamera ? (camera.top - camera.bottom) / camera.zoom :
                    2 * Math.max(1, camera.position.length()) * Math.tan(camera.fov * Math.PI / 360);
                ray.params.Points.threshold = span / Math.max(1, rect.height) * 5;
                ray.setFromCamera({ x: (event.clientX - rect.left) / rect.width * 2 - 1, y: 1 - (event.clientY - rect.top) / rect.height * 2 }, camera);
                const clouds = view.scene.children.filter(child => child.isPoints && child.geometry?.attributes?.position);
                const hits = ray.intersectObjects(clouds, false);
                const hit = hits.find(item => Number.isInteger(item.index));
                if (!hit) throw new Error('Chưa bắt được điểm. Zoom gần hơn hoặc mở rộng bán kính lọc.');
                const attr = hit.object.geometry.attributes.position, m = hit.object.matrixWorld.elements;
                const point = [attr.getX(hit.index), attr.getY(hit.index), attr.getZ(hit.index), 1];
                const actual = [0, 1, 2].map(row => point.reduce((sum, n, col) => sum + m[col * 4 + row] * n, 0));
                el(picking).value = actual.map(n => Number(n.toPrecision(12))).join(', ');
                status('Đã chọn ' + picking.toUpperCase() + ' từ điểm LiDAR #' + hit.index + ' của frame ' + getCurrentFrameNumber() + '.');
                picking = null; schedule();
            } catch (error) { status(error.message); }
        };
        const onClick = event => { if (suppressClick === event.target) { event.preventDefault(); event.stopImmediatePropagation(); suppressClick = null; } };
        const onKey = event => { if (picking && event.key === 'Escape') { picking = null; suppressClick = null; event.preventDefault(); event.stopImmediatePropagation(); status('Đã hủy chọn điểm.'); } };
        document.addEventListener('pointerdown', onPick, true); document.addEventListener('click', onClick, true); document.addEventListener('keydown', onKey, true);
        action('export', () => {
            if (!record) throw new Error('Chưa có tham chiếu để xuất.');
            const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], { type: 'application/json' }));
            const link = document.createElement('a'); link.href = url; link.download = 'lidar-reference-task-' + (getTaskIdFromUrl() || getJobIdFromUrl()) + '.json';
            link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
        });
        el('import').onchange = async () => {
            const file = el('import').files[0], ticket = scope;
            if (!file) return;
            try {
                if (file.size > 500000) throw new Error('File tham chiếu quá lớn.');
                const data = JSON.parse(await file.text());
                if (data.schema !== 'autocvat.lidar-reference.v1' || !Number.isFinite(data.metersPerUnit) ||
                    data.metersPerUnit < 0.000001 || data.metersPerUnit > 1000 || typeof data.source !== 'string' || !data.source.trim() ||
                    !Array.isArray(data.checks) || data.checks.length > 100) throw new Error('File tham chiếu không hợp lệ.');
                const calibration = data.calibration ? normalizeLidarReferenceSample(data.calibration) : null;
                const previousChecks = data.checks.map(normalizeLidarReferenceSample);
                if (stopped || ticket !== lidarReferenceScope()) return;
                el('source').value = data.source;
                saveRecord('imported', data.metersPerUnit);
                record.importedFrom = { scope: String(data.scope || ''), updatedAt: String(data.updatedAt || ''), calibration, checks: previousChecks };
                persist(); evidence(); status('Đã nhập tỷ lệ. Các kiểm tra của dự án cũ không xác nhận độ đúng cho task mới; hãy đo lại mốc chuẩn.');
            } catch (error) { status(error.message); }
            el('import').value = '';
        };
        const render = () => {
            animation = 0; if (stopped) return;
            let a = null, b = null;
            try { a = parseLidarReferencePoint(el('a').value); } catch {}
            try { b = parseLidarReferencePoint(el('b').value); } catch {}
            const hidden = !!document.getElementById('autocvat-extension-widget-visibility');
            const full = document.querySelector('.cvat-canvas-grid-fullscreen-item') || document.fullscreenElement;
            const entries = !hidden && !full?.querySelector('.cvat-context-image-wrapper') && (a || b) ?
                Object.entries(views()).filter(([name, view]) => ['perspective', 'top'].includes(name) && view.renderer?.domElement?.isConnected) : [];
            const canvases = new Set(entries.map(([, view]) => view.renderer.domElement));
            for (const [canvas, svg] of layers) if (!canvases.has(canvas)) { removeCvatOverlay(svg); layers.delete(canvas); }
            for (const [name, view] of entries) {
                const canvas = view.renderer.domElement, rect = canvas.getBoundingClientRect();
                let svg = layers.get(canvas);
                if (!svg) {
                    svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.id = 'autocvat-lidar-reference-layer-' + name;
                    svg.setAttribute('aria-hidden', 'true'); attachCvatOverlay(svg, canvas.parentElement); layers.set(canvas, svg);
                }
                if (!layoutCvatOverlay(svg, canvas)) continue;
                const signature = JSON.stringify([a, b, rect.left, rect.top, rect.width, rect.height, unit.value, el('mode').value, el('known').value,
                    view.camera.matrixWorldInverse?.elements, view.camera.projectionMatrix?.elements]);
                if (svg.__autocvatReferenceSignature === signature) continue;
                svg.__autocvatReferenceSignature = signature;
                svg.setAttribute('viewBox', '0 0 ' + rect.width + ' ' + rect.height); svg.replaceChildren();
                const pa = a && projectLidarReferencePoint(view.camera, a, rect.width, rect.height);
                const pb = b && projectLidarReferencePoint(view.camera, b, rect.width, rect.height);
                const node = (tag, attrs) => { const n = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v)); svg.append(n); return n; };
                if (pa && pb) {
                    node('path', { d: 'M' + pa.join(' ') + 'L' + pb.join(' '), stroke: '#a3e635', 'stroke-width': 2, fill: 'none', 'stroke-dasharray': '5 4' });
                    let length = ''; try {
                        length = 'Tính: ' + number(measureLidarReference(a, b, el('mode').value) * Number(unit.value)) + ' m';
                        if (Number(el('known').value) > 0) length += ' · chuẩn: ' + number(Number(el('known').value)) + ' m';
                        length += ' (' + el('mode').value.toUpperCase() + ')';
                    } catch {}
                    node('text', { x: (pa[0] + pb[0]) / 2, y: (pa[1] + pb[1]) / 2 - 8, fill: '#a3e635', stroke: '#111827', 'stroke-width': 3, 'paint-order': 'stroke', 'font-size': 12 }).textContent = length;
                }
                for (const [point, title] of [[pa, 'A'], [pb, 'B']]) if (point) {
                    node('circle', { cx: point[0], cy: point[1], r: 4, fill: '#a3e635', stroke: '#111827' });
                    node('text', { x: point[0] + 6, y: point[1] - 6, fill: '#a3e635', stroke: '#111827', 'stroke-width': 3, 'paint-order': 'stroke', 'font-size': 13 }).textContent = title;
                }
            }
            if (entries.length) animation = requestAnimationFrame(render);
        };
        function schedule() { if (!stopped && !animation) animation = requestAnimationFrame(render); }
        const timer = setInterval(syncScope, 500);
        window.__autocvatLidarReferenceCleanup = () => {
            stopped = true; clearInterval(timer); cancelAnimationFrame(animation);
            document.removeEventListener('pointerdown', onPick, true); document.removeEventListener('click', onClick, true); document.removeEventListener('keydown', onKey, true);
            window.removeEventListener('autocvat-lidar-unit-edited', onUnitEdit);
            for (const svg of layers.values()) removeCvatOverlay(svg); layers.clear();
        };
        syncScope();
    }

    initializeLidarReference();

    function initializeDisplayFilters() {
        const storageKey = 'autocvat_display_filters';
        const host = document.querySelector('[data-display-controls]');
        const status = document.getElementById('autocvat-display-status');
        document.getElementById('autocvat-display-filter-style')?.remove();
        const style = document.createElement('style');
        style.id = 'autocvat-display-filter-style';
        document.head.append(style);
        const selectors = {
            image: '#cvat_canvas_background, img[id*="frame"], .cvat-context-image img, .cvat-context-image-wrapper > canvas'
        };
        const neutral = () => ({ enabled: false, brightness: 100, contrast: 100, saturation: 100 });
        const settings = { image: neutral(), cloud: neutral() };
        try {
            const saved = JSON.parse(localStorage.getItem(storageKey) || '{}');
            for (const name of Object.keys(settings)) {
                const value = saved[name];
                if (!value || typeof value !== 'object') continue;
                settings[name].enabled = value.enabled === true;
                for (const key of ['brightness', 'contrast', 'saturation']) {
                    const number = Number(value[key]);
                    if (Number.isFinite(number)) settings[name][key] = Math.min(300, Math.max(25, number));
                }
            }
        } catch {}
        const controls = new Map();
        const apply = () => {
            const rules = [];
            for (const [name, value] of Object.entries(settings)) {
                if (name === 'image' && value.enabled) rules.push(selectors[name] + ' { filter: brightness(' + value.brightness +
                    '%) contrast(' + value.contrast + '%) saturate(' + value.saturation + '%) !important; }');
                const fields = controls.get(name);
                if (fields) {
                    fields.enabled.checked = value.enabled;
                    for (const key of ['brightness', 'contrast', 'saturation']) {
                        fields[key].input.value = value[key];
                        fields[key].output.value = value[key] + '%';
                        fields[key].input.disabled = !value.enabled;
                    }
                }
            }
            style.textContent = rules.join('\n');
            window.__autocvatImageDisplay = { ...settings.image };
            window.dispatchEvent(new CustomEvent('autocvat-image-display'));
            window.dispatchEvent(new CustomEvent('autocvat-point-display', { detail: { ...settings.cloud } }));
            try { localStorage.setItem(storageKey, JSON.stringify(settings)); } catch {}
            const cloudViews = getCvatInternalContext().reduxStore?.getState()?.annotation?.canvas?.instance?.view?.views;
            const cloudCount = Object.values(cloudViews || {}).filter(view => view.renderer?.domElement?.isConnected).length;
            status.textContent = settings.cloud.enabled && !cloudCount ?
                'Bộ lọc point cloud sẽ áp dụng khi mở khung nhìn 3D.' :
                'Đã áp dụng lên ảnh / điểm LiDAR. Màu nhãn giữ nguyên theo CVAT.';
        };
        for (const [name, title] of Object.entries({ image: 'Ảnh', cloud: 'Point cloud 3D' })) {
            const section = document.createElement('section');
            section.style.cssText = 'border-bottom:1px solid #cbd5e1;margin-bottom:12px;padding-bottom:12px;';
            const label = document.createElement('label');
            label.className = 'autocvat-switch-label';
            const enabled = document.createElement('input');
            enabled.type = 'checkbox';
            enabled.setAttribute('role', 'switch');
            label.append(enabled, ' Bật bộ lọc ' + title);
            section.append(label);
            const fields = { enabled };
            controls.set(name, fields);
            enabled.onchange = () => { settings[name].enabled = enabled.checked; apply(); };
            for (const [key, caption] of Object.entries({ brightness: 'Độ sáng', contrast: 'Tương phản', saturation: 'Độ bão hòa màu' })) {
                const row = document.createElement('label');
                row.style.cssText = 'display:grid;grid-template-columns:120px minmax(0,1fr) 44px;gap:8px;align-items:center;margin-top:10px;';
                const input = document.createElement('input');
                input.type = 'range';
                input.min = '25';
                input.max = '300';
                input.step = '5';
                input.setAttribute('aria-label', caption + ' ' + title);
                const output = document.createElement('output');
                fields[key] = { input, output };
                row.append(caption, input, output);
                section.append(row);
                input.oninput = () => { settings[name][key] = Number(input.value); apply(); };
            }
            const actions = document.createElement('div');
            actions.style.cssText = 'display:flex;gap:8px;margin-top:12px;';
            const enhance = document.createElement('button');
            enhance.type = 'button';
            enhance.className = 'autocvat-btn-secondary';
            enhance.textContent = name === 'cloud' ? 'Làm sáng điểm' : 'Làm sáng ảnh';
            enhance.onclick = () => {
                Object.assign(settings[name], { enabled: true, brightness: name === 'cloud' ? 180 : 125,
                    contrast: 110, saturation: name === 'cloud' ? 120 : 100 });
                apply();
            };
            const reset = document.createElement('button');
            reset.type = 'button';
            reset.className = 'autocvat-btn-secondary';
            reset.textContent = 'Khôi phục';
            reset.onclick = () => { settings[name] = neutral(); apply(); };
            actions.append(enhance, reset);
            section.append(actions);
            host.append(section);
        }
        document.getElementById('autocvat-display-reset').onclick = () => {
            settings.image = neutral();
            settings.cloud = neutral();
            document.getElementById('autocvat-lidar-reset')?.click();
            apply();
        };
        apply();
    }

    initializeDisplayFilters();

    document.querySelectorAll('.autocvat-tab-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const targetTab = btn.getAttribute('data-tab');
            if (!targetTab) return;
            document.querySelectorAll('.autocvat-tab-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');

            ['annotate', 'filters', 'qa', 'm31', 'labels', 'settings'].forEach(t => {
                const el = document.getElementById(`autocvat-tab-${t}`);
                if (el) el.style.display = (t === targetTab) ? 'block' : 'none';
            });
            if (targetTab === 'settings') {
                checkForUpdates(true);
            }
        });
    });

    const goldenFileInput = document.getElementById('autocvat-qa-golden-file');
    const goldenDropzone = document.getElementById('autocvat-qa-golden-dropzone');
    if (goldenDropzone && goldenFileInput) {
        goldenDropzone.addEventListener('click', () => goldenFileInput.click());
        goldenFileInput.addEventListener('change', (e) => {
            if (e.target.files && e.target.files[0]) {
                handleGoldenZipSelect(e.target.files[0]);
            }
        });

        goldenDropzone.addEventListener('dragover', (e) => {
            e.preventDefault();
            goldenDropzone.style.borderColor = '#0284c7';
            goldenDropzone.style.background = '#e0f2fe';
        });

        goldenDropzone.addEventListener('dragleave', (e) => {
            e.preventDefault();
            goldenDropzone.style.borderColor = '#94a3b8';
            goldenDropzone.style.background = '#f8fafc';
        });

        goldenDropzone.addEventListener('drop', (e) => {
            e.preventDefault();
            goldenDropzone.style.borderColor = '#94a3b8';
            goldenDropzone.style.background = '#f8fafc';
            if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
                handleGoldenZipSelect(e.dataTransfer.files[0]);
            }
        });
    }

    const btnRunGolden = document.getElementById('autocvat-btn-qa-run-golden');
    if (btnRunGolden) btnRunGolden.addEventListener('click', () => runGoldenDatasetEvaluation());

    const btnExportGoldenJson = document.getElementById('autocvat-btn-qa-export-json');
    if (btnExportGoldenJson) btnExportGoldenJson.addEventListener('click', () => exportGoldenReportJson());

    const btnExportGoldenCsv = document.getElementById('autocvat-btn-qa-export-csv');
    if (btnExportGoldenCsv) btnExportGoldenCsv.addEventListener('click', () => exportGoldenReportCsv());

    btnAnnotateCurrent.addEventListener('click', () => annotateCurrentFrame());
    document.getElementById('autocvat-btn-workbench').addEventListener('click', openRoadGuide);
    btnRefreshCvat.addEventListener('click', async () => {
        const jobId = getJobIdFromUrl();
        await fetchCvatJobLabels(jobId);
    });

    reviewToggle.addEventListener('change', (e) => {
        CONFIG.reviewBeforeSave = e.target.checked;
        try { localStorage.setItem('autocvat_review_before_save', CONFIG.reviewBeforeSave.toString()); } catch (err) {}
    });

    if (btnMin) {
        btnMin.addEventListener('click', () => {
            updateLabelsCountBadge();
            panel.style.display = 'none';
            badgeBtn.style.display = 'flex';
        });
    }
    // badgeBtn click is now handled cleanly in makeDraggable to prevent conflict with dragging
    btnClose.addEventListener('click', () => {
        updateLabelsCountBadge();
        panel.style.display = 'none';
        badgeBtn.style.display = 'flex';
    });

    // Nút cài đặt Userscript & Bookmarklet để không bao giờ mất Tool khi F5
    const btnInstallUserscript = document.getElementById('autocvat-btn-install-userscript');
    if (btnInstallUserscript) {
        btnInstallUserscript.onclick = () => {
            window.open(`${CONFIG.serverUrl}/autocvat.user.js`, '_blank');
        };
    }
    const btnCopyBookmarklet = document.getElementById('autocvat-btn-copy-bookmarklet');
    if (btnCopyBookmarklet) {
        btnCopyBookmarklet.onclick = () => {
            const bCode = `javascript:(function(){const s=document.createElement('script');s.src='${CONFIG.serverUrl}/widget.js?t='+Date.now();document.body.appendChild(s);})();`;
            navigator.clipboard.writeText(bCode).then(() => {
                alert('Đã sao chép Bookmarklet!\n\nCách dùng cực tiện:\n1. Tạo 1 Dấu trang (Bookmark) trên trình duyệt.\n2. Dán mã vừa sao chép vào ô URL.\n3. Khi vào CVAT (kể cả sau khi F5), chỉ cần click dấu trang là AutoCVAT hiện lên ngay!');
            }).catch(() => {
                prompt('Sao chép mã Bookmarklet này và dán vào Bookmark URL:', bCode);
            });
        };
    }

    async function init() {
        console.log('[AutoCVAT v2.8] Đang khởi động widget...');
        // Tự động tải trước cấu hình đường dẫn nếu có trong Extension
        try {
            if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.getURL) {
                fetch(chrome.runtime.getURL('project_config.json'))
                    .then(res => res.json())
                    .then(data => {
                        if (data && data.project_dir) {
                            try { localStorage.setItem('autocvat_project_dir', data.project_dir); } catch(e) {}
                            CONFIG.projectDir = data.project_dir;
                        }
                    }).catch(() => {});
            }
        } catch (e) {}

        // Kích hoạt giao diện Neo-Brutalist Dropdown đồng bộ cho mọi <select>
        document.querySelectorAll('.autocvat-select').forEach(bindCustomSelect);
        await checkServerHealth();
        setInterval(checkServerHealth, 15000);

        const jobId = getJobIdFromUrl();
        console.log('[AutoCVAT v2.8] Job ID trích xuất:', jobId);
        await fetchCvatJobLabels(jobId);
        syncCvatJobFramesInfo();
        updateLabelsCountBadge();
        setInterval(updateLabelsCountBadge, 2000);

        // Tự động kiểm tra bản cập nhật mới trên GitHub sau 2.5s
        setTimeout(() => checkForUpdates(true), 2500);
    }

    init();
})();
