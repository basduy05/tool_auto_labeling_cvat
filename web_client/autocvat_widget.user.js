// ==UserScript==
// @name         AutoCVAT Assistant - Team A-005 Crack The Egg
// @namespace    http://tampermonkey.net/
// @version      2.13.2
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

/**
 * AutoCVAT v2.11.0 - In-Browser Smart Annotation Assistant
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
    const APP_VERSION = '2.13.2';
    const APP_COMMIT_SHA = '6808c68';

    // =========================================================================
    // HỆ THỐNG BIỂU TƯỢNG VECTOR SVG (100% SVG)
    // =========================================================================
        const EXACT_EGG_BASE64 = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAB4AAAAeCAYAAAA7MK6iAAAJ0ElEQVR4ATSWC2xV9R3HP/9zeu9tC7cPoLQFWnk5EGzLS0EBFclQYyxEmVk2o4ZEI0anzjnJXDS6TM2M4pYpasAsOpctOspbxQEKiFAKpTwK5U2BPmihz9vbx73nv+//Vs+9v/N//B7f3+uc//Feeu9tu3bjcrt2k2jjE5o7Wm4r3N6GJ7V+0lZsGFxXSGbdpmeso4rNz9p1oopNT0nmCevkKzZK1uk5kmxFyt7ylG3HWyu+I4fpzSo+zeKyShaX7GNJ2X6WTDtAeeleUSVLSrVfWkV5WTXlJZXcp3X59KOUTz/G4mkaHZUdZHHpfspFiyWTGiW3WPYWi7ekrEq2Kykv2ye5ytR8ZtEZPNxlLcZ4GBPCEMHTaHE/MW0ANuEmGDcnjDGRFKERPPEQT/LGIOGUpjFpGM/JutF326l9CeKkpCVQz8c4MEdeCPwsrX2c0E9kIxO19rWfpjE9RcZoRDbldGAcsJcy7qXlpGxY2cM5QJqckK5kMbpJ1sNzyj5WAk6InyJKK5CEjCKDImNjOCWLk83UPBNrMtwWJr0EvAwJD6TWmghIdoMQQWMXNtYP0nP7WE3192zQq7VLpa9lCBc5xqUoQ37k4RmD58njZAtGnuPICJQM0Ij49NUqMQI1HiZN2fJGYpNysC3A+mNIHlEmgv6fMIUHnsGNciOIyYavVUgCYayrn1/I7ksLeHfPr/nbDw/z7+oFBPLcuCwpwtSoNZIzypjxIpD2M3C6HbJ7qR3OnccUaS5Nh2Usuiye7lg1l0tbEB4vQIG7iJXylbvu4XdfPsX2K4/xv6ZlvPjV0yz/fBnXOlxmMqQaxoH093XTl0in9myh1mmy4ZwXWJvMZ+bCSJdqUpcdRB4ElghkzoX0OXIiTnwgkxVbHuC/JxaxaHYBD9+ZxiMLQyyd53Ho2mwe+PiXNHdFsYo23j+Uw7UeyWAYGZkC1lOBam87s/DvGE5LfhdW+ClUaZhUxEbAqQnQ/RWm81/09cX4y7bZVLbexuP3ZlA6zlMJXIMF3FySy6JJDaTFGih/+xa6BNrZHcZLi7LnQCbjxuby4T+O89zv9/Dq5ghvfTKKNz6dwwefxQUgG2aooFX3tGF4qdBVE6NHiKCNE60TWXfmQZbdFWJUtiF/KATWcPpkPTUH62i82MAd868nOnY2r3xWwEAiE+NHyRmeT/WRq6z99Ih49zNu5v0cPtlDd8d5pk9V+VCFbRyZAtujiPU3qKttr7yK8OcdD1E+xydvCBRlGaVQ2+qB8ROLyM0dwk1zSulsa+Pushjf7LV09uWSPayY6WVKswKYsWQZY6aUsGPrl5QUVrH61W5unTmUIAmJhGrtj8AkHXC4GBMei1FX9iSiDKSXMaHQ4+ZRPlfjlpaYRb5yqu4CucOyCcnbgvwcqrZvZ9LtS9iybyQTx1/Hy2/uZvepMghns+WLT4n/8CXHvknw/f5e9U2IY6d89h4MYRKtLhI8038eBuqVAp+l/3yZaGaYSXkesQG41GklZKQIo8aMJCtHDXPiTZI1r1E2eyZ+byOrDszn5Ll+HlwyjSsN52m7uJP3XsognBOwsGQ4f32jmbpzAf0DPgnZrDvr4SLxjBcFX684vRAKcj3uuyXM6CyPxm7r+KglCIKAa8e3cvm797hnRiO/KN1AULeaOQXHyVf01zoDyqZkMG/KaV58PJ/RhVGefmEqlRfbuWtyHq+8Us/4sTncOLUAo8bCy8azuhmviLd2PUZN03iBBRxvSXKpQ91n5ZzI1Sa/+QOeuXUVeWylqGCAF+a+Tfjk+5jmSl7/uJF4HEKhXGLxLAKTz+ybZzB36XQudsaZPXw4r75xmREjohSPzsIYH0+mFZVHayzKo4sySU+DsgKP/gAw+htDOJJB25R3OHygmWAggQ0sOw8U0l6ykhFji/nhzDBaO0cQySgkO3c0tScBL8qv7i/FGz+C9AyPaEvAylWnyUz3xBQbwSbV47F+H6Onuzdh+O6CQwWD4+qmf+xSFaOy4mz4Op/t26IUZzWTaVuYXDoZfJ9QJMzUG/JoutLHdUVZ0jAgp196cR6H+xJMGJ3JmW/b2bytGXd56DFqbDesOzqLSEjCblfkYQZ/Rgs5F+6oYevhG2m9bRt1JV9Tc3Y0A001ZCuNQwvH8tEX9eQM6eSmskANeg10qNjgKr5p5/U/lbHr8lVmTsihurJD0VilWkySDRQOS5Az1NMmArS6DZIBPHmev/A1EndvIrdwHPkTp9H58+8Yc/ty+pOG4rEFXG7slV4PRocNgTN+VbauYpIXGTa0kRdWqP5F17hzQR9WfCGJ757heA/xfhBGitCVlagDpR8D6UOiRHPzNNUCiI4oIPDT6RuQg1qjQ9+qrlg9M+6FlK5Tasg8rPaFzpTrw/zmsWzmzIqAl45SHSgt3bQ3N1BzunPQsN7qBsvPYqt0N/Is9dfc/khaC69eGe3q7KbhkjurLcYMwfrDxVQEfaehT10WdGmd1H6OdIXlnEzGBKx3dEE0xt3Fm7nQIAd6Lfn9O5nV/hytkfnc1P4skaBF4g5UNjRz/wZls1Nvtl6lqe1sLQtniGcF6D6H/NGQlFe9R7WpDOibzSRcU1lIYXsCTnYQ8mLMnXSRqu9rONcKRwfmU5XzDnm9u6jMfpe4l+ewRJaEFE+3WJrcW03JqNwj470dLF4oAH3NGNsnOR/8YtAXCWjfpd7qZa1zXpug2FM1dpOH5h5h2shadm2v5mxTgtomn53Bcpo7SVGTxsvthuON0BlXQMmAA3uP0XLqBH9Yeo6QacCoUS2KWmBG5vHGgInIfALdIJBTRlFr9SOwTyQ9n/eXHydev4ddOw7qeeymtnsSDW3Q0G5TdEXgA3I8rvRWKdJD3+7h3kk1PPsoeLZbwamuYdU4UqDOlXc6LvEKwH2boSv9OvBzNQHPmDQIjVHwhtG5XVSsqKTUX0fFJxvY8J/tHD54gpoDdSk6rHHrxu/5fPVaLuzewjN3nuDvK7rw6FE0IqvCd2+D+HEMvZBo0qgM+ALzhmD66iGpSATtYULgvFUdrJpjTF6cD58/x5qHVjM7eyOx6o+IH1otWkOPxuyWjTxSuos1v73AH5enkR4JsPr0tZ5epUoxyWZInNVeD0YHP7KpDYWYDq7xcJeRs67o+vQcFBiQguqQaOCe+V2seX4P298Vraxkx8q9mu8XHeH15zwW3KJM6Wwe1FNak+0Qygc/C5KNELSlbFnXbM5+4JpM9U01HHhVF4pYf2gK66uvF40TFWt9A+trZrKhZgYbDk1n/aGprDt0o3hObgLrqzJEmYN0cBTrD05mfbV4+4Zor1Dy0jkou9WyVT1ePNl2GDWlOJsH6sfxfwAAAP//+0ZwAgAAAAZJREFUAwA0cnN0zSQntgAAAABJRU5ErkJggg==';

const ICONS = {
        pixelEgg: `<img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAB4AAAAeCAYAAAA7MK6iAAAJ0ElEQVR4ATSWC2xV9R3HP/9zeu9tC7cPoLQFWnk5EGzLS0EBFclQYyxEmVk2o4ZEI0anzjnJXDS6TM2M4pYpasAsOpctOspbxQEKiFAKpTwK5U2BPmihz9vbx73nv+//Vs+9v/N//B7f3+uc//Feeu9tu3bjcrt2k2jjE5o7Wm4r3N6GJ7V+0lZsGFxXSGbdpmeso4rNz9p1oopNT0nmCevkKzZK1uk5kmxFyt7ylG3HWyu+I4fpzSo+zeKyShaX7GNJ2X6WTDtAeeleUSVLSrVfWkV5WTXlJZXcp3X59KOUTz/G4mkaHZUdZHHpfspFiyWTGiW3WPYWi7ekrEq2Kykv2ye5ytR8ZtEZPNxlLcZ4GBPCEMHTaHE/MW0ANuEmGDcnjDGRFKERPPEQT/LGIOGUpjFpGM/JutF326l9CeKkpCVQz8c4MEdeCPwsrX2c0E9kIxO19rWfpjE9RcZoRDbldGAcsJcy7qXlpGxY2cM5QJqckK5kMbpJ1sNzyj5WAk6InyJKK5CEjCKDImNjOCWLk83UPBNrMtwWJr0EvAwJD6TWmghIdoMQQWMXNtYP0nP7WE3192zQq7VLpa9lCBc5xqUoQ37k4RmD58njZAtGnuPICJQM0Ij49NUqMQI1HiZN2fJGYpNysC3A+mNIHlEmgv6fMIUHnsGNciOIyYavVUgCYayrn1/I7ksLeHfPr/nbDw/z7+oFBPLcuCwpwtSoNZIzypjxIpD2M3C6HbJ7qR3OnccUaS5Nh2Usuiye7lg1l0tbEB4vQIG7iJXylbvu4XdfPsX2K4/xv6ZlvPjV0yz/fBnXOlxmMqQaxoH093XTl0in9myh1mmy4ZwXWJvMZ+bCSJdqUpcdRB4ElghkzoX0OXIiTnwgkxVbHuC/JxaxaHYBD9+ZxiMLQyyd53Ho2mwe+PiXNHdFsYo23j+Uw7UeyWAYGZkC1lOBam87s/DvGE5LfhdW+ClUaZhUxEbAqQnQ/RWm81/09cX4y7bZVLbexuP3ZlA6zlMJXIMF3FySy6JJDaTFGih/+xa6BNrZHcZLi7LnQCbjxuby4T+O89zv9/Dq5ghvfTKKNz6dwwefxQUgG2aooFX3tGF4qdBVE6NHiKCNE60TWXfmQZbdFWJUtiF/KATWcPpkPTUH62i82MAd868nOnY2r3xWwEAiE+NHyRmeT/WRq6z99Ih49zNu5v0cPtlDd8d5pk9V+VCFbRyZAtujiPU3qKttr7yK8OcdD1E+xydvCBRlGaVQ2+qB8ROLyM0dwk1zSulsa+Pushjf7LV09uWSPayY6WVKswKYsWQZY6aUsGPrl5QUVrH61W5unTmUIAmJhGrtj8AkHXC4GBMei1FX9iSiDKSXMaHQ4+ZRPlfjlpaYRb5yqu4CucOyCcnbgvwcqrZvZ9LtS9iybyQTx1/Hy2/uZvepMghns+WLT4n/8CXHvknw/f5e9U2IY6d89h4MYRKtLhI8038eBuqVAp+l/3yZaGaYSXkesQG41GklZKQIo8aMJCtHDXPiTZI1r1E2eyZ+byOrDszn5Ll+HlwyjSsN52m7uJP3XsognBOwsGQ4f32jmbpzAf0DPgnZrDvr4SLxjBcFX684vRAKcj3uuyXM6CyPxm7r+KglCIKAa8e3cvm797hnRiO/KN1AULeaOQXHyVf01zoDyqZkMG/KaV58PJ/RhVGefmEqlRfbuWtyHq+8Us/4sTncOLUAo8bCy8azuhmviLd2PUZN03iBBRxvSXKpQ91n5ZzI1Sa/+QOeuXUVeWylqGCAF+a+Tfjk+5jmSl7/uJF4HEKhXGLxLAKTz+ybZzB36XQudsaZPXw4r75xmREjohSPzsIYH0+mFZVHayzKo4sySU+DsgKP/gAw+htDOJJB25R3OHygmWAggQ0sOw8U0l6ykhFji/nhzDBaO0cQySgkO3c0tScBL8qv7i/FGz+C9AyPaEvAylWnyUz3xBQbwSbV47F+H6Onuzdh+O6CQwWD4+qmf+xSFaOy4mz4Op/t26IUZzWTaVuYXDoZfJ9QJMzUG/JoutLHdUVZ0jAgp196cR6H+xJMGJ3JmW/b2bytGXd56DFqbDesOzqLSEjCblfkYQZ/Rgs5F+6oYevhG2m9bRt1JV9Tc3Y0A001ZCuNQwvH8tEX9eQM6eSmskANeg10qNjgKr5p5/U/lbHr8lVmTsihurJD0VilWkySDRQOS5Az1NMmArS6DZIBPHmev/A1EndvIrdwHPkTp9H58+8Yc/ty+pOG4rEFXG7slV4PRocNgTN+VbauYpIXGTa0kRdWqP5F17hzQR9WfCGJ757heA/xfhBGitCVlagDpR8D6UOiRHPzNNUCiI4oIPDT6RuQg1qjQ9+qrlg9M+6FlK5Tasg8rPaFzpTrw/zmsWzmzIqAl45SHSgt3bQ3N1BzunPQsN7qBsvPYqt0N/Is9dfc/khaC69eGe3q7KbhkjurLcYMwfrDxVQEfaehT10WdGmd1H6OdIXlnEzGBKx3dEE0xt3Fm7nQIAd6Lfn9O5nV/hytkfnc1P4skaBF4g5UNjRz/wZls1Nvtl6lqe1sLQtniGcF6D6H/NGQlFe9R7WpDOibzSRcU1lIYXsCTnYQ8mLMnXSRqu9rONcKRwfmU5XzDnm9u6jMfpe4l+ewRJaEFE+3WJrcW03JqNwj470dLF4oAH3NGNsnOR/8YtAXCWjfpd7qZa1zXpug2FM1dpOH5h5h2shadm2v5mxTgtomn53Bcpo7SVGTxsvthuON0BlXQMmAA3uP0XLqBH9Yeo6QacCoUS2KWmBG5vHGgInIfALdIJBTRlFr9SOwTyQ9n/eXHydev4ddOw7qeeymtnsSDW3Q0G5TdEXgA3I8rvRWKdJD3+7h3kk1PPsoeLZbwamuYdU4UqDOlXc6LvEKwH2boSv9OvBzNQHPmDQIjVHwhtG5XVSsqKTUX0fFJxvY8J/tHD54gpoDdSk6rHHrxu/5fPVaLuzewjN3nuDvK7rw6FE0IqvCd2+D+HEMvZBo0qgM+ALzhmD66iGpSATtYULgvFUdrJpjTF6cD58/x5qHVjM7eyOx6o+IH1otWkOPxuyWjTxSuos1v73AH5enkR4JsPr0tZ5epUoxyWZInNVeD0YHP7KpDYWYDq7xcJeRs67o+vQcFBiQguqQaOCe+V2seX4P298Vraxkx8q9mu8XHeH15zwW3KJM6Wwe1FNak+0Qygc/C5KNELSlbFnXbM5+4JpM9U01HHhVF4pYf2gK66uvF40TFWt9A+trZrKhZgYbDk1n/aGprDt0o3hObgLrqzJEmYN0cBTrD05mfbV4+4Zor1Dy0jkou9WyVT1ePNl2GDWlOJsH6sfxfwAAAP//+0ZwAgAAAAZJREFUAwA0cnN0zSQntgAAAABJRU5ErkJggg==" alt="egg" style="width:20px; height:20px; border-radius:3px; border:1.5px solid #000; vertical-align:middle; display:inline-block; flex-shrink:0; box-shadow:1px 1px 0 #000;">`,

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
        test: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2v7.31L4.89 17.5a2 2 0 0 0 1.73 2.5h10.76a2 2 0 0 0 1.73-2.5L14 9.31V2"></path><path d="M8.5 2h7"></path><path d="M7 16h10"></path></svg>`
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

    // Tiêm Fonts: Sử dụng System Font Fallbacks chuẩn Neo-Brutalist & Monospace,
    // hoàn toàn tuân thủ Content Security Policy (CSP - style-src) và tương thích 100% môi trường offline/intranet.
    // Nếu trang mẹ cho phép và chưa nạp, thử nạp an toàn không gây block
    try {
        if (!document.getElementById('autocvat-google-fonts') && !window.__AUTOCVAT_NO_REMOTE_FONTS__) {
            // Không tiêm link stylesheet ngoài để triệt tiêu vi phạm CSP style-src
        }
    } catch (e) {}

    // Giao diện sáng màu (Light Theme)
    // Giao diện Neo-Brutalist Technical Pixel Gaming & Safety Playbook (Team A-005 Crack The Egg)
    const styleElement = document.createElement('style');
    styleElement.id = 'autocvat-styles';
    styleElement.textContent = `
        

        /* Custom Slim Scrollbars */
        #autocvat-widget-root ::-webkit-scrollbar,
        #autocvat-preview-modal ::-webkit-scrollbar,
        #autocvat-ab-modal ::-webkit-scrollbar,
        #autocvat-global-popover::-webkit-scrollbar,
        #autocvat-global-popover ::-webkit-scrollbar,
        .autocvat-table-container::-webkit-scrollbar {
            width: 6px;
            height: 6px;
        }
        #autocvat-widget-root ::-webkit-scrollbar-track,
        #autocvat-preview-modal ::-webkit-scrollbar-track,
        #autocvat-ab-modal ::-webkit-scrollbar-track,
        #autocvat-global-popover::-webkit-scrollbar-track,
        #autocvat-global-popover ::-webkit-scrollbar-track,
        .autocvat-table-container::-webkit-scrollbar-track {
            background: #f1f5f9;
            border-radius: 3px;
        }
        #autocvat-widget-root ::-webkit-scrollbar-thumb,
        #autocvat-preview-modal ::-webkit-scrollbar-thumb,
        #autocvat-ab-modal ::-webkit-scrollbar-thumb,
        #autocvat-global-popover::-webkit-scrollbar-thumb,
        #autocvat-global-popover ::-webkit-scrollbar-thumb,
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
        .autocvat-table-container::-webkit-scrollbar-thumb:hover {
            background: #fbbf24;
        }

        :root {
            --autocvat-font-pixel: 'Handjet', 'Courier New', Consolas, Monaco, monospace;
            --autocvat-font-body: 'Manrope', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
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

        /* Đồng bộ hóa 100% font chữ Manrope Bold cho toàn bộ các phần tử */
        #autocvat-widget-root,
        #autocvat-widget-root *,
        #autocvat-preview-modal,
        #autocvat-preview-modal *,
        #autocvat-ab-modal,
        #autocvat-ab-modal *,
        #autocvat-global-popover,
        #autocvat-global-popover * {
            font-family: var(--autocvat-font-body);
            font-weight: 700;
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

        /* Custom Neo-Brutalist Checkbox: Dấu V (✓) và Dấu X (✕) */
        .autocvat-custom-chk {
            appearance: none !important;
            -webkit-appearance: none !important;
            width: 22px !important;
            height: 22px !important;
            border: 2px solid #000000 !important;
            border-radius: 4px !important;
            background-color: #fee2e2 !important; /* Đỏ nhạt khi chưa tích */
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
        /* Chưa tích: Dấu X đỏ đậm */
        .autocvat-custom-chk::before {
            content: '✕';
            font-size: 12px;
            font-weight: 900;
            color: #dc2626;
            line-height: 1;
            display: block;
        }
        /* Đã tích: Dấu V (✓) xanh lá đậm trên nền xanh mint */
        .autocvat-custom-chk:checked {
            background-color: #dcfce7 !important;
            border-color: #000000 !important;
        }
        .autocvat-custom-chk:checked::before {
            content: '✓';
            font-size: 14px;
            font-weight: 900;
            color: #15803d;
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
                <button class="autocvat-tab-btn" data-tab="compare">${ICONS.compare} So sánh A/B</button>
                <button class="autocvat-tab-btn" data-tab="qa">${ICONS.test} Kiểm thử</button>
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
                        <span>⚡ AN TOÀN ĐỂ SẢN XUẤT • SẢN XUẤT PHẢI AN TOÀN</span>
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
                            <option value="auto">✨ Tự động nhận diện & Chọn Model tối ưu (Khuyên dùng)</option>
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

                    <div class="autocvat-form-group" style="display: flex; gap: 8px;">
                        <button class="autocvat-btn-primary" id="autocvat-btn-annotate-current" style="flex: 2;">
                            ${ICONS.annotate} Gán nhãn frame này
                        </button>
                        <button class="autocvat-btn-secondary" id="autocvat-btn-refresh-cvat" style="flex: 1;" title="Đồng bộ lại nhãn & làm mới">
                            ${ICONS.reload} Tải lại
                        </button>
                    </div>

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
                            <span id="autocvat-error-badge" style="display: inline-flex; align-items: center; gap: 3px; font-weight: 800; font-size: 10px; padding: 2px 6px; border-radius: 3px; border: 1.5px solid #000000; background: #fecdd3; color: #9f1239;">
                                🔴 LỖI HỆ THỐNG
                            </span>
                            <span id="autocvat-error-close" style="cursor: pointer; font-weight: 800; font-size: 13px; color: #475569; padding: 0 4px;" title="Đóng thông báo">✕</span>
                        </div>
                        <div id="autocvat-error-title" style="font-weight: 800; color: #881337; margin-bottom: 3px; font-size: 11px;">
                            Không kết nối được AI Server
                        </div>
                        <div id="autocvat-error-desc" style="color: #4c0519; font-size: 10.5px; line-height: 1.4; margin-bottom: 6px;">
                            Hãy chạy file Start_AutoCVAT_Server.bat để khởi động AI Server.
                        </div>
                        <div style="display: flex; gap: 6px; margin-top: 6px;">
                            <button id="autocvat-btn-retry-annotate" class="autocvat-btn-primary" style="flex: 1; padding: 4px 8px; font-size: 10.5px; background: #facc15; color: #000000;">
                                🔄 Thử lại ngay
                            </button>
                            <button id="autocvat-btn-copy-error" class="autocvat-btn-secondary" style="flex: 1; padding: 4px 8px; font-size: 10.5px;">
                                📋 Sao chép lỗi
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
                                <option value="next5" selected>⚡ 5 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="next10">⚡ 10 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="next20">⚡ 20 frame tiếp theo (Từ frame hiện tại)</option>
                                <option value="toEnd">🏁 Đến hết Job (Từ hiện tại → Frame cuối)</option>
                                <option value="allJob">🌐 Toàn bộ Job (Từ đầu → Frame cuối)</option>
                                <option value="custom">✏️ Tùy chỉnh (Từ frame ... đến frame ...)</option>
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

                <!-- TAB 2: SO SÁNH A/B MODEL -->
                <div id="autocvat-tab-compare" style="display: none;">
                    <div style="font-size: 11px; font-weight: 600; color: #475569; margin-bottom: 8px;">
                        Chạy thử nghiệm 2 model cùng lúc trên frame hiện tại để so sánh kết quả và chọn phương án tối ưu nhất.
                    </div>
                    <div class="autocvat-form-group">
                        <label>Mô hình A (Mặc định: Toàn diện COCO):</label>
                        <select class="autocvat-select" id="autocvat-model-a-select">
                            <option value="yolo11m.pt" selected>YOLO11 Medium (Bắt xe máy & người ở xa)</option>
                            <option value="yolo11s.pt">YOLO11 Small</option>
                            <option value="yolo11n.pt">YOLO11 Nano</option>
                        </select>
                    </div>
                    <div class="autocvat-form-group">
                        <label>Mô hình B (Mặc định: Chuyên sâu xe cộ VN):</label>
                        <select class="autocvat-select" id="autocvat-model-b-select">
                            <option value="vinai_vehicle_best.pt" selected>Xe cộ VN (VinAI Model - Car/Truck/Bus/Van)</option>
                            <option value="yolo11n-pose.pt">YOLO11 Pose (Khớp Skeleton)</option>
                            <option value="yolov8m-seg.pt">YOLOv8 Medium Seg (Polygon)</option>
                        </select>
                    </div>
                    <button class="autocvat-btn-primary" id="autocvat-btn-run-ab" style="margin-top: 10px;">
                        ${ICONS.compare} Chạy So Sánh A / B Trên Frame Hiện Tại
                    </button>
                </div>

                <!-- TAB KIỂM THỬ: UNIVERSAL AUTOQC STUDIO -->
                <div id="autocvat-tab-qa" style="display: none;">
                    <!-- CẤU HÌNH HỢP ĐỒNG DỮ LIỆU (ODCS v3.2 & PANDERA SCHEMA) -->
                    <div style="background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; box-shadow: 2px 2px 0 #000;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px;">
                            <span style="font-weight: 800; font-size: 10.5px; text-transform: uppercase; color: #1e293b;">📜 Hợp Đồng Dữ Liệu (ODCS v3.2)</span>
                            <span style="font-size: 8.5px; font-weight: 800; padding: 1px 5px; border-radius: 4px; background: #e0f2fe; color: #0284c7; border: 1px solid #38bdf8;">Pandera Engine</span>
                        </div>
                        <div style="display: flex; gap: 6px; align-items: center; margin-bottom: 4px;">
                            <select id="autocvat-qa-contract-preset" class="autocvat-select" style="flex: 1; font-size: 10px; padding: 4px 6px; font-weight: 700;">
                                <option value="job33_traffic" selected>VinAI Day 09 - Traffic Surveillance (Job 33 Khuyên dùng)</option>
                                <option value="day10_standard">VinAI Day 10 - Standard Quality Contract</option>
                                <option value="dms_face_pose">VinAI DMS Driver Monitoring (ASIL-B Safety)</option>
                                <option value="strict_production">Mission-Critical Production Contract (Khắt khe)</option>
                                <option value="custom">📁 Tải lên tệp Data Contract (.yaml)...</option>
                            </select>
                            <button type="button" id="autocvat-qa-contract-download-btn" class="autocvat-btn" title="Tải tệp hợp đồng ODCS v3.2 (.yaml) mẫu về máy" style="padding: 4px 8px; font-size: 10px; font-weight: 800; background: #ffffff; color: #000; border: 1.5px solid #000; border-radius: 4px; box-shadow: 1.5px 1.5px 0 #000; cursor: pointer; white-space: nowrap; display: flex; align-items: center; gap: 4px;">
                                <span>📥 Tải .yaml</span>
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
                            <span>🏢</span> Kiểm định Job CVAT (Live)
                        </button>
                        <button type="button" class="autocvat-qa-subtab-btn" id="autocvat-qa-btn-mode-golden" style="flex: 1; padding: 6px 6px; font-size: 10.5px; font-weight: 700; border-radius: 4px; border: 2px solid #000000; background: #ffffff; color: #475569; box-shadow: 2px 2px 0px #000000; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 5px; transition: all 0.15s ease;">
                            <span>📦</span> Golden Dataset (.zip)
                        </button>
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
                                <span style="font-weight: 800; font-size: 10.5px; text-transform: uppercase; color: #1e293b;">📊 Phân Tích & Biểu Đồ Trực Quan</span>
                                <span style="font-size: 8.5px; font-weight: 800; padding: 1px 5px; border-radius: 4px; background: #fef08a; color: #854d0e; border: 1px solid #eab308;">Visual Analytics</span>
                            </div>

                            <!-- BIỂU ĐỒ 1: PHÂN BỐ NHÃN (CLASS DISTRIBUTION BARS) -->
                            <div style="margin-bottom: 8px;">
                                <div style="font-size: 9.5px; font-weight: 800; color: #475569; margin-bottom: 4px;">1. Phân bố Nhãn & Tỉ lệ Lớp (Class Distribution)</div>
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
                                <div style="font-size: 9.5px; font-weight: 800; color: #475569; margin-bottom: 4px;">3. Phát hiện Dị tật Hình học (Degenerate & OOB Outliers)</div>
                                <div id="autocvat-qa-chart-outliers-list" style="display: flex; flex-direction: column; gap: 4px; font-size: 9px;"></div>
                            </div>
                        </div>

                        <!-- REVIEW QUEUE (HUMAN IN THE LOOP) -->
                        <div id="autocvat-qa-job-queue-card" style="display: none; background: #ffffff; border: 2px solid #000; border-radius: 6px; padding: 8px; box-shadow: 2px 2px 0 #000;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                <span style="font-weight: 800; font-size: 10.5px; text-transform: uppercase; color: #1e293b;">Hàng Đợi Duyệt (Review Queue)</span>
                                <span id="autocvat-qa-job-queue-count" style="font-size: 9px; font-weight: 800; padding: 1px 5px; border-radius: 4px; background: #fee2e2; color: #991b1b; border: 1px solid #f87171;">0 frame</span>
                            </div>
                            <p style="font-size: 9px; color: #64748b; margin: 0 0 6px 0;">Ưu tiên theo Điểm Rủi ro (Risk Scoring). Bấm nút 🔍 để canvas CVAT tự nhảy đến frame đó.</p>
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
                                <div style="font-size: 20px; margin-bottom: 4px;">📦</div>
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
                                    <span>📁 Định dạng: <strong id="autocvat-qa-res-fmt">--</strong></span>
                                    <span>🖼️ Tổng ảnh: <strong id="autocvat-qa-res-imgs">--</strong></span>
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

                <!-- TAB 3: DANH SÁCH NHÃN -->
                <div id="autocvat-tab-labels" style="display: none;">
                    <div id="autocvat-labels-alert" style="display: none;" class="autocvat-alert-box">
                        <div style="font-weight: 800; margin-bottom: 4px;">⚠️ Chưa tự động nhận diện được nhãn từ CVAT.</div>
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

                    <!-- CẬP NHẬT HỆ THỐNG TỰ ĐỘNG (AUTO-UPDATE) -->
                    <div style="background: #ffffff; border: 2.5px solid #000000; border-radius: 6px; box-shadow: 3px 3px 0px #000000; padding: 10px; margin-bottom: 12px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                            <div style="font-weight: 800; font-size: 11.5px; color: #0f172a; display: flex; align-items: center; gap: 6px;">
                                <span style="display: inline-flex; align-items: center; color: #000000;">${ICONS.reload}</span>
                                <span>Cập Nhật Hệ Thống Tự Động</span>
                            </div>
                            <span id="autocvat-update-status-pill" style="background: #f1f5f9; color: #475569; border: 1.5px solid #000000; border-radius: 3px; font-size: 9.5px; font-weight: 800; padding: 2px 7px;">
                                Sẵn sàng
                            </span>
                        </div>
                        <div id="autocvat-update-desc" style="font-size: 10.5px; color: #475569; margin-bottom: 8px; line-height: 1.4;">
                            Tự động kiểm tra và kéo mã nguồn mới nhất từ GitHub. Sau khi cập nhật sẽ tự động dọn sạch toàn bộ thư mục tạm:
                        </div>
                        <div style="display: flex; gap: 6px; margin-bottom: 6px;">
                            <button type="button" class="autocvat-btn-primary" id="autocvat-btn-auto-update" style="flex: 1; padding: 7px 10px; font-size: 11px; justify-content: center; gap: 6px; display: inline-flex; align-items: center;">
                                <span id="autocvat-btn-auto-update-icon" style="display: inline-flex; align-items: center;">${ICONS.bolt}</span>
                                <span id="autocvat-btn-auto-update-text">Cập nhật tự động ngay</span>
                            </button>
                            <button type="button" class="autocvat-btn-secondary" id="autocvat-btn-check-update" style="padding: 7px 10px; font-size: 11px; justify-content: center; gap: 6px; display: inline-flex; align-items: center;" title="Kiểm tra xem có commit mới trên GitHub không">
                                <span id="autocvat-btn-check-update-icon" style="display: inline-flex; align-items: center;">${ICONS.reload}</span>
                                <span>Kiểm tra</span>
                            </button>
                        </div>
                        <div id="autocvat-update-log" style="font-size: 10px; color: #15803d; font-weight: 700; display: none; padding-top: 4px;">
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
                        <span>Chọn tất cả</span>
                    </label>
                </div>
                <div class="autocvat-table-container" style="max-height: 250px;">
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

        <!-- CỬA SỔ SO SÁNH A/B MODEL -->
        <div id="autocvat-ab-modal">
            <div class="autocvat-modal-header" id="autocvat-ab-drag-handle">
                <div class="autocvat-modal-title">
                    <span>${ICONS.compare}</span>
                    <span>So sánh kết quả Model A vs Model B</span>
                </div>
                <button class="autocvat-icon-btn" id="autocvat-ab-btn-close">${ICONS.close}</button>
            </div>
            <div class="autocvat-modal-body">
                <div class="autocvat-tabs" style="margin-bottom: 10px;">
                    <button class="autocvat-tab-btn active" id="autocvat-tab-ab-a">Model A (<span id="autocvat-count-a">0</span>)</button>
                    <button class="autocvat-tab-btn" id="autocvat-tab-ab-b">Model B (<span id="autocvat-count-b">0</span>)</button>
                    <button class="autocvat-tab-btn" id="autocvat-tab-ab-ens">Hợp nhất (<span id="autocvat-count-ens">0</span>)</button>
                </div>
                <div id="autocvat-ab-tab-content" style="font-size: 11px; min-height: 180px;"></div>
            </div>
            <div class="autocvat-modal-footer">
                <button class="autocvat-btn-secondary" id="autocvat-ab-btn-cancel">${ICONS.close} Đóng</button>
                <button class="autocvat-btn-primary" id="autocvat-ab-btn-apply" style="width: auto;">
                    ${ICONS.check} <span id="autocvat-ab-apply-text">Áp dụng kết quả này</span>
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
            const customText = `✏️ Tùy chỉnh (Frame ${s} → Frame ${e})`;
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

    // A/B Modal References
    const abModal = document.getElementById('autocvat-ab-modal');
    const btnRunAb = document.getElementById('autocvat-btn-run-ab');
    const abBtnClose = document.getElementById('autocvat-ab-btn-close');
    const abBtnCancel = document.getElementById('autocvat-ab-btn-cancel');
    const abBtnApply = document.getElementById('autocvat-ab-btn-apply');
    const modelASelect = document.getElementById('autocvat-model-a-select');
    const modelBSelect = document.getElementById('autocvat-model-b-select');
    const tabAbA = document.getElementById('autocvat-tab-ab-a');
    const tabAbB = document.getElementById('autocvat-tab-ab-b');
    const tabAbEns = document.getElementById('autocvat-tab-ab-ens');
    const countA = document.getElementById('autocvat-count-a');
    const countB = document.getElementById('autocvat-count-b');
    const countEns = document.getElementById('autocvat-count-ens');
    const abTabContent = document.getElementById('autocvat-ab-tab-content');
    const abApplyText = document.getElementById('autocvat-ab-apply-text');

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
    makeDraggable(abModal, document.getElementById('autocvat-ab-drag-handle'));

    // =========================================================================
    // HỆ THỐNG ĐÁNH GIÁ & TỰ ĐỘNG CHỌN MODEL TỐI ƯU
    // =========================================================================
    function evaluateOptimalModel() {
        const task = CONFIG.task;
        const enabledLabels = CONFIG.cvatLabels.filter(l => l.enabled);
        const labelNames = enabledLabels.map(l => l.name.toLowerCase());

        let targetModel = 'yolo11m.pt';
        let title = 'YOLO11 Medium';
        let badge = 'Độ chuẩn cao';
        let strength = 'Bắt trọn xe máy, xe đạp, người đi bộ và vật thể nhỏ ở xa trong ảnh đông đúc.';

        const hasFaceLabels = enabledLabels.some(l => l.category === 'face');
        if (task === 'face' || hasFaceLabels) {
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

    modelSelect.addEventListener('change', () => {
        const selectedModel = modelSelect.value || '';
        if (selectedModel.includes('-seg') || selectedModel.includes('sam')) {
            if (taskSelect && taskSelect.value !== 'segment') {
                taskSelect.value = 'segment';
                CONFIG.task = 'segment';
            }
        } else if (selectedModel.includes('-pose') || selectedModel.includes('face_dms')) {
            if (taskSelect && taskSelect.value !== 'pose') {
                taskSelect.value = 'pose';
                CONFIG.task = 'pose';
            }
        }
        updateModelRecommendationCard();
    });
    taskSelect.addEventListener('change', (e) => {
        CONFIG.task = e.target.value;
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
        let badge = '🔴 LỖI HỆ THỐNG';
        let badgeColor = '#9f1239';
        let badgeBg = '#fecdd3';
        let title = 'Không kết nối được AI Server';
        let explanation = 'Trình duyệt không thể kết nối tới AI Server tại <code>' + (CONFIG.serverUrl || 'http://127.0.0.1:5000') + '</code>.';
        let solution = 'Hãy nhấp đúp file <strong>Start_AutoCVAT_Server.bat</strong> trong thư mục dự án để khởi động AI Server, sau đó bấm <strong>Thử lại ngay</strong>.';

        const lower = rawMsg.toLowerCase();

        if (lower.includes('failed to fetch') || lower.includes('networkerror') || lower.includes('err_connection') || lower.includes('quá lâu') || lower.includes('abort') || lower.includes('không kết nối')) {
            type = 'SYSTEM';
            badge = '🔴 LỖI HỆ THỐNG';
            badgeColor = '#9f1239';
            badgeBg = '#fecdd3';
            title = 'AI Server Chưa Bật hoặc Mất Kết Nối';
            explanation = 'Không thể gửi yêu cầu tới AI Server tại <code>' + (CONFIG.serverUrl || 'http://127.0.0.1:5000') + '</code> (Failed to fetch).';
            solution = 'Hãy chắc chắn rằng cửa sổ <strong>Start_AutoCVAT_Server.bat</strong> đang chạy (cổng 5000). Nếu server crash hoặc chưa bật, hãy khởi động server rồi bấm nút <strong>Thử lại ngay</strong>.';
        } else if (lower.includes('503') || lower.includes('weights') || lower.includes('mediapipe') || lower.includes('cuda') || lower.includes('out of memory') || lower.includes('oom') || lower.includes('cannot open') || lower.includes('chưa khởi tạo')) {
            type = 'MODEL';
            badge = '🟡 LỖI MÔ HÌNH AI';
            badgeColor = '#854d0e';
            badgeBg = '#fef08a';
            title = 'Mô Hình Không Phù Hợp hoặc Thiếu Trọng Số';
            explanation = `Mô hình <strong>[${activeModel}]</strong> gặp sự cố khi suy luận: ${rawMsg}`;
            solution = 'Mô hình này chưa tải xong file weights hoặc yêu cầu VRAM/RAM vượt mức hiện tại. Hãy chọn mô hình nhẹ hơn (như <strong>YOLO11 Nano</strong> hoặc <strong>MediaPipe Face Landmarker</strong>) và thử lại.';
        } else if (lower.includes('invalid length') || lower.includes('skeleton') || (lower.includes('cvat api lỗi') && lower.includes('shapes'))) {
            type = 'CVAT';
            badge = '🔵 LỖI ĐỒNG BỘ SHAPE CVAT';
            badgeColor = '#1e40af';
            badgeBg = '#bfdbfe';
            title = 'Toạ Độ Không Khớp Chuẩn CVAT API (Skeleton/Shape Length)';
            explanation = `CVAT từ chối lưu dữ liệu: ${rawMsg}. Cấu trúc toạ độ (points/elements) của hình vẽ chưa khớp yêu cầu của loại nhãn trong CVAT.`;
            solution = 'Hệ thống đã tự động chuẩn hóa toạ độ points: [] cho Skeleton và ánh xạ elements theo sublabels CVAT. Hãy bấm <strong>Thử lại ngay</strong> để lưu lại nhãn.';
        } else if (lower.includes('blob') || lower.includes('canvas') || lower.includes('frame') || lower.includes('401') || lower.includes('403') || lower.includes('token') || lower.includes('cvat')) {
            type = 'CVAT';
            badge = '🔵 LỖI DỮ LIỆU CVAT';
            badgeColor = '#1e40af';
            badgeBg = '#bfdbfe';
            title = 'Không Trích Xuất Được Ảnh Frame Từ CVAT';
            explanation = `Lỗi giao tiếp với canvas CVAT: ${rawMsg}`;
            solution = 'Hãy thử chuyển qua frame tiếp theo rồi quay lại, hoặc F5 tải lại trang CVAT để làm mới phiên làm việc.';
        } else {
            type = 'UNKNOWN';
            badge = '⚪ LỖI PHÁT SINH';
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
            `Phân loại: ${badge.replace(/^[^\s]+\s*/, '')}`,
            `Tiêu đề: ${title}`,
            `Thông điệp lỗi gốc: ${rawMsg}`,
            `Mô hình AI: ${activeModel}`,
            `Frame: ${frameNo} (Job ID: ${jobId})`,
            `Server URL: ${CONFIG.serverUrl || 'http://127.0.0.1:5000'}`,
            `Trình duyệt: ${navigator.userAgent}`,
            '=================================='
        ].join('\n');

        return { type, badge, badgeColor, badgeBg, title, explanation, solution, rawMsg, reportText };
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
            badgeEl.textContent = diag.badge;
            badgeEl.style.color = diag.badgeColor;
            badgeEl.style.background = diag.badgeBg;
        }
        if (titleEl) titleEl.textContent = diag.title;
        if (descEl) descEl.innerHTML = `${diag.explanation}<br><span style="margin-top:3px; display:inline-block; font-size:10px; color:#64748b;">👉 ${diag.solution}</span>`;

        banner.style.display = 'block';

        if (btnRetry) {
            btnRetry.onclick = () => {
                banner.style.display = 'none';
                if (typeof retryCallback === 'function') retryCallback();
            };
        }
        if (btnCopy) {
            btnCopy.innerHTML = '📋 Sao chép lỗi';
            btnCopy.onclick = async () => {
                try {
                    await navigator.clipboard.writeText(diag.reportText);
                    btnCopy.innerHTML = '✅ Đã sao chép!';
                    setTimeout(() => { if (btnCopy) btnCopy.innerHTML = '📋 Sao chép lỗi'; }, 2000);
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

        statusMsg.textContent = '✅ Đã lưu nhãn vào CVAT thành công! (Canvas & Danh sách nhãn đã hiển thị ngay lập tức không cần reload)';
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

    async function getFrameBlob(jobId, frameNo, mode = 'api') {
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
        if (canvas) {
            return new Promise((resolve) => {
                canvas.toBlob((blob) => resolve(blob), 'image/jpeg', 0.95);
            });
        }
        throw new Error(`Không thể lấy hình ảnh frame ${frameNo}`);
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
    function formatCvatShape(rawShape, labelDef) {
        const attrList = [];
        if (labelDef && Array.isArray(labelDef.attributes)) {
            for (const attr of labelDef.attributes) {
                const attrName = (attr.name || '').toLowerCase().trim();
                const inputType = (attr.inputType || attr.input_type || '').toLowerCase().trim();
                let defVal = attr.defaultValue !== undefined ? attr.defaultValue : (attr.default_value !== undefined ? attr.default_value : '');
                let rawValues = Array.isArray(attr.values) ? attr.values : [];
                let val = defVal;

                if (attrName === 'occluded_level') {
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
                    if (rawShape[attrName] !== undefined) {
                        val = String(rawShape[attrName]);
                    } else if (val === '' && rawValues.length > 0) {
                        val = String(rawValues[0]);
                    }
                }

                if (inputType === 'select' && rawValues.length > 0) {
                    const inList = rawValues.some(v => String(v).trim().toLowerCase() === String(val).trim().toLowerCase());
                    if (!inList) {
                        val = String(rawValues[0]);
                    }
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
            if (clean.length >= 4 || (targetType === 'points' && clean.length >= 2)) {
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
        const cleanShapes = deduplicateShapes(shapes);
        const csrfToken = getCsrfToken();
        const headers = { 'Content-Type': 'application/json' };
        if (csrfToken) headers['X-CSRFToken'] = csrfToken;

        const formattedShapes = cleanShapes.map(s => {
            const labelDef = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id));
            return formatCvatShape(s, labelDef);
        });

        const resp = await fetch(`/api/jobs/${jobId}/annotations/?action=create`, {
            method: 'PATCH',
            credentials: 'include',
            headers: headers,
            body: JSON.stringify({ shapes: formattedShapes, tracks: [], tags: [] })
        });
        if (!resp.ok) {
            const errBody = await resp.text();
            throw new Error(`CVAT API Lỗi (${resp.status}): ${errBody}`);
        }
        const createdData = await resp.json();

        // Nạp trực tiếp kết quả vào bộ nhớ (in-memory AnnotationsCollection) của CVAT
        try {
            const ctx = getCvatInternalContext();
            if (ctx.jobInstance && ctx.jobInstance.annotations && typeof ctx.jobInstance.annotations.import === 'function') {
                await ctx.jobInstance.annotations.import(createdData);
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

    function updatePreviewOverlayPosition() {
        const svg = document.getElementById('autocvat-canvas-overlay');
        const bgCanvas = document.getElementById('cvat_canvas_background') ||
                         document.querySelector('.cvat-canvas-container canvas') ||
                         document.querySelector('canvas');
        if (svg && bgCanvas) {
            const rect = bgCanvas.getBoundingClientRect();
            svg.style.setProperty('left', `${rect.left}px`, 'important');
            svg.style.setProperty('top', `${rect.top}px`, 'important');
            svg.style.setProperty('width', `${rect.width}px`, 'important');
            svg.style.setProperty('height', `${rect.height}px`, 'important');
        }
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
            } else if ((s.type === 'polygon' || s.type === 'mask') && pts && pts.length >= 6) {
                const poly = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
                const pointsStr = [];
                for (let k = 0; k < pts.length; k += 2) {
                    pointsStr.push(`${pts[k]},${pts[k+1]}`);
                }
                poly.setAttribute('points', pointsStr.join(' '));
                poly.setAttribute('fill', strokeColor);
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

        if (!previewOverlayResizeHandler) {
            previewOverlayResizeHandler = () => updatePreviewOverlayPosition();
            window.addEventListener('resize', previewOverlayResizeHandler);
            window.addEventListener('wheel', previewOverlayResizeHandler, { passive: true });
        }
    }

    function removePreviewOverlay() {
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
    function openPreviewModal(shapes, frameNo, modelUsed, timing, onConfirm, onCancel) {
        currentPreviewShapes = shapes.map(s => ({ ...s, selected: true }));

        previewMeta.textContent = `Frame ${frameNo} • ${shapes.length} đối tượng phát hiện • Model: ${modelUsed} (${timing ? timing.inference_ms + 'ms' : ''})`;

        const modalWidth = Math.min(580, window.innerWidth - 30);
        const startLeft = Math.max(10, Math.round((window.innerWidth - modalWidth) / 2));
        previewModal.style.setProperty('position', 'fixed', 'important');
        previewModal.style.setProperty('width', `${modalWidth}px`, 'important');
        previewModal.style.setProperty('left', `${startLeft}px`, 'important');
        previewModal.style.setProperty('top', '80px', 'important');
        previewModal.style.setProperty('transform', 'none', 'important');
        previewModal.style.setProperty('right', 'auto', 'important');
        previewModal.style.setProperty('margin', '0', 'important');
        previewModal.style.display = 'flex';
        renderPreviewOverlay(currentPreviewShapes);

        function renderModalTable() {
            previewTbody.innerHTML = '';
            currentPreviewShapes.forEach((s, idx) => {
                const labelDef = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id)) || {};
                const tr = document.createElement('tr');
                if (!s.selected) tr.style.opacity = '0.5';

                const occClass = s.occluded_level === '2' ? 'autocvat-chip-occ2' : (s.occluded_level === '1' ? 'autocvat-chip-occ1' : 'autocvat-chip-occ0');

                tr.innerHTML = `
                    <td style="text-align:center;">
                        <input type="checkbox" class="autocvat-custom-chk autocvat-row-chk" data-idx="${idx}" ${s.selected ? 'checked' : ''}>
                    </td>
                    <td>
                        <span class="autocvat-badge" style="background:${labelDef.color || '#2563eb'}; color:#fff;">
                            ${s.label_name || 'obj'}
                        </span>
                    </td>
                    <td><strong>${s.confidence ? s.confidence + '%' : 'N/A'}</strong></td>
                    <td>
                        <span class="autocvat-chip ${occClass}">occ: ${s.occluded_level || '0'}</span>
                        ${s.truncated === 'yes' ? '<span class="autocvat-chip autocvat-chip-trunc">trunc</span>' : ''}
                        ${s.can_review === 'true' ? '<span class="autocvat-chip" style="background:#f3e8ff; color:#6b21a8;">review</span>' : ''}
                    </td>
                    <td style="font-size:10px; color:#64748b;">
                        [${(s.points || []).slice(0, 4).join(', ')}]
                    </td>
                `;

                tr.querySelector('.autocvat-row-chk').addEventListener('change', (e) => {
                    s.selected = e.target.checked;
                    s.disabled = !s.selected;
                    renderPreviewOverlay(currentPreviewShapes);
                    updateConfirmCount();
                });

                previewTbody.appendChild(tr);
            });
            updateConfirmCount();
        }

        function updateConfirmCount() {
            const count = currentPreviewShapes.filter(s => s.selected).length;
            previewConfirmText.textContent = `Xác nhận & Lưu (${count}/${currentPreviewShapes.length} đối tượng)`;
            previewBtnConfirm.disabled = (count === 0);
        }

        renderModalTable();

        previewSelectAll.onchange = (e) => {
            const val = e.target.checked;
            currentPreviewShapes.forEach(s => { s.selected = val; s.disabled = !val; });
            renderModalTable();
            renderPreviewOverlay(currentPreviewShapes);
        };

        previewBtnConfirm.onclick = async () => {
            const approved = currentPreviewShapes.filter(s => s.selected);
            previewModal.style.display = 'none';
            removePreviewOverlay();
            if (onConfirm) {
                try {
                    await onConfirm(approved);
                } catch (err) {
                    console.error('[AutoCVAT] Lỗi khi xác nhận lưu nhãn:', err);
                    alert(`Lỗi khi lưu nhãn vào CVAT: ${err.message}`);
                }
            }
        };

        const doCancel = () => {
            previewModal.style.display = 'none';
            removePreviewOverlay();
            if (onCancel) onCancel();
        };

        previewBtnClose.onclick = doCancel;
        previewBtnCancel.onclick = doCancel;
    }

    // =========================================================================
    // CỬA SỔ SO SÁNH 2 MODEL (A/B TESTING CONTROLLER)
    // =========================================================================
    let currentAbData = null;
    let currentAbActiveTab = 'ens';

    async function runAbComparison() {
        const jobId = getJobIdFromUrl();
        if (!jobId) return alert('Không tìm thấy Job ID CVAT.');

        const frameNo = getCurrentFrameNumber();
        const modelA = modelASelect.value;
        const modelB = modelBSelect.value;

        btnRunAb.disabled = true;
        btnRunAb.textContent = 'Đang chạy Model A và Model B đồng thời...';

        try {
            startLiveProgress(`Chạy So Sánh A/B: Frame ${frameNo}...`);
            updateLiveProgress(30, 'Đọc frame', 'Lấy hình ảnh từ CVAT...');
            const imageBlob = await getFrameBlob(jobId, frameNo, CONFIG.frameSource);

            updateLiveProgress(60, 'Suy luận A/B', `Chạy song song [${modelA}] & [${modelB}]...`);
            const formData = new FormData();
            formData.append('file', imageBlob, `frame_${frameNo}.jpg`);
            formData.append('model_a', modelA);
            formData.append('model_b', modelB);
            formData.append('conf', CONFIG.conf.toString());
            formData.append('iou', CONFIG.iou.toString());
            formData.append('imgsz', CONFIG.imgsz.toString());
            formData.append('frame_number', frameNo.toString());

            const mappingList = CONFIG.cvatLabels.filter(l => l.enabled).map(l => ({
                cvat_id: l.id,
                name: l.name,
                yolo_cls: l.yolo_cls,
                enabled: true
            }));
            formData.append('label_mapping', JSON.stringify(mappingList));

            const resp = await smartFetch(`${CONFIG.serverUrl}/predict_ab`, {
                method: 'POST',
                body: formData
            });
            if (!resp.ok) throw new Error(await resp.text());

            currentAbData = await resp.json();
            finishLiveProgress(true, 'Hoàn thành so sánh A/B!');

            countA.textContent = currentAbData.model_a.detected_count;
            countB.textContent = currentAbData.model_b.detected_count;
            countEns.textContent = currentAbData.ensemble.detected_count;

            openAbModal(frameNo);
        } catch (e) {
            console.error('[AutoCVAT A/B]', e);
            alert(`Lỗi so sánh A/B: ${e.message}`);
            finishLiveProgress(false, e.message);
        } finally {
            btnRunAb.disabled = false;
            btnRunAb.innerHTML = `${ICONS.compare} Chạy So Sánh A / B Trên Frame Hiện Tại`;
        }
    }

    function openAbModal(frameNo) {
        if (!currentAbData) return;
        const modalWidth = Math.min(620, window.innerWidth - 30);
        const startLeft = Math.max(10, Math.round((window.innerWidth - modalWidth) / 2));
        abModal.style.setProperty('position', 'fixed', 'important');
        abModal.style.setProperty('width', `${modalWidth}px`, 'important');
        abModal.style.setProperty('left', `${startLeft}px`, 'important');
        abModal.style.setProperty('top', '80px', 'important');
        abModal.style.setProperty('transform', 'none', 'important');
        abModal.style.setProperty('right', 'auto', 'important');
        abModal.style.setProperty('margin', '0', 'important');
        abModal.style.display = 'flex';
        renderAbTab('ens');

        tabAbA.onclick = () => renderAbTab('a');
        tabAbB.onclick = () => renderAbTab('b');
        tabAbEns.onclick = () => renderAbTab('ens');

        abBtnApply.onclick = () => {
            let chosenShapes = [];
            let chosenTitle = '';
            if (currentAbActiveTab === 'a') {
                chosenShapes = currentAbData.model_a.shapes;
                chosenTitle = `Model A (${currentAbData.model_a.name})`;
            } else if (currentAbActiveTab === 'b') {
                chosenShapes = currentAbData.model_b.shapes;
                chosenTitle = `Model B (${currentAbData.model_b.name})`;
            } else {
                chosenShapes = currentAbData.ensemble.shapes;
                chosenTitle = `Hợp nhất (${currentAbData.ensemble.name})`;
            }

            abModal.style.display = 'none';
            removePreviewOverlay();

            openPreviewModal(
                chosenShapes,
                frameNo,
                chosenTitle,
                { inference_ms: currentAbData.total_ms },
                async (confirmedShapes) => {
                    const jobId = getJobIdFromUrl();
                    await pushShapesToCvat(jobId, confirmedShapes);
                    statusMsg.textContent = `Đã lưu ${confirmedShapes.length} đối tượng từ ${chosenTitle}!`;
                    await triggerCvatCanvasRefresh();
                }
            );
        };

        abBtnClose.onclick = () => { abModal.style.display = 'none'; removePreviewOverlay(); };
        abBtnCancel.onclick = () => { abModal.style.display = 'none'; removePreviewOverlay(); };
    }

    function renderAbTab(tabKey) {
        currentAbActiveTab = tabKey;
        [tabAbA, tabAbB, tabAbEns].forEach(t => t.classList.remove('active'));

        let dataset = null;
        if (tabKey === 'a') {
            tabAbA.classList.add('active');
            dataset = currentAbData.model_a;
            abApplyText.textContent = `Áp dụng Model A (${dataset.detected_count} đối tượng)`;
        } else if (tabKey === 'b') {
            tabAbB.classList.add('active');
            dataset = currentAbData.model_b;
            abApplyText.textContent = `Áp dụng Model B (${dataset.detected_count} đối tượng)`;
        } else {
            tabAbEns.classList.add('active');
            dataset = currentAbData.ensemble;
            abApplyText.textContent = `Áp dụng Hợp nhất Ensemble (${dataset.detected_count} đối tượng)`;
        }

        renderPreviewOverlay(dataset.shapes);

        let html = `
            <div style="background:#f8fafc; padding:8px; border-radius:5px; margin-bottom:8px; border:1px solid #e2e8f0;">
                <strong>${dataset.name}</strong> • ${dataset.detected_count} đối tượng • ${dataset.inference_ms ? dataset.inference_ms + 'ms' : ''}
            </div>
            <div style="display:flex; flex-wrap:wrap; gap:4px;">
        `;
        dataset.shapes.forEach(s => {
            const labelDef = CONFIG.cvatLabels.find(l => String(l.id) === String(s.label_id)) || {};
            html += `
                <span class="autocvat-badge" style="background:${labelDef.color || '#2563eb'}; color:#fff; font-size:10px;">
                    ${s.label_name} (${s.confidence}%)
                </span>
            `;
        });
        html += `</div>`;
        abTabContent.innerHTML = html;
    }

    btnRunAb.addEventListener('click', runAbComparison);

    // =========================================================================
    // HỆ THỐNG THAM CHIẾU NHÃN MODEL (MODEL LABEL MAPPING SYSTEM)
    // =========================================================================
    const MODEL_TARGET_OPTIONS = [
        { value: 'auto', label: '✨ Tự động nhận diện (Auto)' },
        { optgroup: 'Phát hiện đối tượng (Detection)' },
        { value: 'motorcycle', label: '🏍️ Xe máy / Mô tô' },
        { value: 'car', label: '🚗 Ô tô con (car)' },
        { value: 'truck', label: '🚚 Xe tải (truck)' },
        { value: 'bus', label: '🚌 Xe buýt (bus)' },
        { value: 'van', label: '🚐 Xe van / Bán tải' },
        { value: 'bicycle', label: '🚲 Xe đạp (bicycle)' },
        { value: 'person', label: '🚶 Người đi bộ (person)' },
        { value: 'tuktuk', label: '🛺 Xe lam / Tuk-tuk' },
        { value: 'three_wheeler', label: '🛺 Xe 3 bánh / Three Wheeler (Đông Nam Á)' },
        { value: 'cyclo', label: '🚲 Xích lô (cyclo)' },
        { optgroup: 'Phân vùng Promptable (SAM Pixel Mask)' },
        { value: 'sam_mask', label: '🟣 SAM Promptable Pixel Mask (Polygon)' },
        { optgroup: 'Khung xương (Human Pose VF17)' },
        { value: 'person_vf17', label: '🦴 Khung xương VF17' },
        { optgroup: 'Khuôn mặt (Face Landmarks 7 vùng)' },
        { value: 'longmaytrai', label: '🤨 Lông mày trái' },
        { value: 'longmayphai', label: '🤨 Lông mày phải' },
        { value: 'songmui', label: '👃 Sống mũi' },
        { value: 'mattrai', label: '👁️ Mắt trái' },
        { value: 'matphai', label: '👁️ Mắt phải' },
        { value: 'moingoai', label: '👄 Môi ngoài' },
        { value: 'moitrong', label: '👄 Môi trong' },
        { value: 'face', label: '👤 Khuôn mặt (Face BBox)' },
        { optgroup: 'Bỏ qua (Ignore)' },
        { value: 'ignore', label: '🚫 Bỏ qua (Không gán)' }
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
    async function fetchCvatJobLabels(jobId) {
        statusMsg.textContent = 'Đang đồng bộ nhãn từ CVAT...';
        let rawLabels = [];
        const taskId = getTaskIdFromUrl();

        // Nguồn 1: window.cvat.job
        if (window.cvat && window.cvat.job && Array.isArray(window.cvat.job.labels) && window.cvat.job.labels.length > 0) {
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

        if (rawLabels.length > 0) {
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

        CONFIG.cvatLabels = rawLabels.map(l => {
            const cleanName = (l.name || '').toLowerCase().trim().replace(/[-_]/g, ' ');
            const noSpace = cleanName.replace(/\s+/g, '');
            let isIgnore = /^(ignore|dont_care|dontcare|void|background|misc|other)/i.test(cleanName);
            let matchedYoloCls = 0;
            let category = 'detect';
            let enabled = !isIgnore;
            let targetRef = 'auto';

            // 1. Nhận diện Face Landmarks & Face Skeletons (7 bộ phận giải phẫu mặt) - ƯU TIÊN CAO NHẤT
            if (noSpace.includes('longmaytrai') || (cleanName.includes('eyebrow') && cleanName.includes('left')) || noSpace.includes('chanmaytrai')) {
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

        const hasFaceLabels = CONFIG.cvatLabels.some(l => l.category === 'face');
        if (hasFaceLabels && taskSelect) {
            CONFIG.task = 'face';
            taskSelect.value = 'face';
            const taskTrigger = taskSelect.parentElement?.querySelector('.autocvat-custom-select-trigger span');
            if (taskTrigger) taskTrigger.textContent = 'Điểm khuôn mặt (Face Landmarks)';
        }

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
                        ${isSel ? '<span class="check-badge">✓</span>' : ''}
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
            let currentLabelText = '✨ Tự động nhận diện (Auto)';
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
    async function annotateCurrentFrame(targetFrameNo = null, isBatch = false) {
        if (CONFIG.isProcessing && !isBatch) return;

        let awaitingReview = false;
        const jobId = getJobIdFromUrl();
        const enabledLabels = CONFIG.cvatLabels.filter(l => l.enabled);
        if (!enabledLabels.length) {
            return alert('Bạn chưa bật bất kỳ nhãn nào để gán. Hãy vào tab "Nhãn" và bật ít nhất một nhãn hoặc bấm "Nạp bộ nhãn Giao thông VN"!');
        }

        const frameNo = (targetFrameNo !== null) ? targetFrameNo : getCurrentFrameNumber();
        if (!isBatch) {
            CONFIG.isProcessing = true;
            btnAnnotateCurrent.disabled = true;
            startLiveProgress(`Frame ${frameNo}: Khởi tạo...`);
        }

        try {
            updateLiveProgress(25, `Frame ${frameNo}: Đọc ảnh`, 'Đang lấy hình ảnh gốc từ CVAT...');
            const imageBlob = await getFrameBlob(jobId, frameNo, CONFIG.frameSource);

            updateLiveProgress(45, `Frame ${frameNo}: Chuẩn bị`, 'Đang nén và gửi lên Model Server...');
            const formData = new FormData();
            formData.append('file', imageBlob, `frame_${frameNo}.jpg`);

            let activeModel = modelSelect.value;
            if (activeModel === 'auto') {
                const opt = evaluateOptimalModel();
                activeModel = opt.model;
            }

            formData.append('model_name', activeModel);
            formData.append('task', CONFIG.task);
            formData.append('conf', CONFIG.conf.toString());
            formData.append('iou', CONFIG.iou.toString());
            formData.append('imgsz', CONFIG.imgsz.toString());
            formData.append('minimize_points', CONFIG.minimizePoints.toString());
            formData.append('frame_number', frameNo.toString());

            const mappingList = enabledLabels.map(l => ({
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
                calibrate_landmarks: true
            }));

            updateLiveProgress(70, `Frame ${frameNo}: Suy luận AI`, `Model [${activeModel}] đang quét đối tượng...`);
            const predictResp = await smartFetch(`${CONFIG.serverUrl}/predict`, {
                method: 'POST',
                body: formData
            });
            if (!predictResp.ok) throw new Error(`Inference lỗi: ${await predictResp.text()}`);

            const result = await predictResp.json();
            const shapes = deduplicateShapes(result.shapes || []);
            const timeInfo = result.timing ? `(${result.timing.inference_ms}ms)` : '';

            if (shapes.length === 0) {
                const hint = (activeModel === 'mediapipe-face')
                    ? 'MediaPipe không tìm thấy khuôn mặt trong frame này (do tài xế cúi quá thấp hoặc bị che khuất). Bạn có thể bấm gán lại ngay hoặc đổi model.'
                    : 'Không phát hiện đối tượng khớp nhãn đã chọn trong frame này.';
                statusMsg.textContent = `Frame ${frameNo}: ${hint}`;
                if (!isBatch) {
                    finishLiveProgress(true, `Frame ${frameNo}: Không tìm thấy đối tượng khớp.`);
                    CONFIG.isProcessing = false;
                    btnAnnotateCurrent.disabled = false;
                    btnAnnotateCurrent.innerHTML = `${ICONS.annotate} Gán nhãn frame này`;
                }
                return [];
            }

            const shouldReview = reviewToggle.checked && !isBatch;
            if (shouldReview) {
                awaitingReview = true;
                finishLiveProgress(true, `Quét xong ${shapes.length} đối tượng. Chờ bạn kiểm tra & xác nhận...`);
                openPreviewModal(
                    shapes,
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
                    }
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
                btnAnnotateCurrent.innerHTML = `${ICONS.annotate} Gán nhãn frame này`;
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
        statusMsg.textContent = `✅ Chuỗi Batch hoàn tất: Đã gán ${totalShapes} đối tượng trên ${processedFrames}/${actualCount} frame!`;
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
                if (data.has_update) {
                    // Kích hoạt banner nhắc nhở người dùng trên header
                    if (updateBanner) {
                        updateBanner.style.display = 'flex';
                        if (updateBannerText) {
                            if (data.is_patch || data.update_type === 'patch') {
                                const patchMsg = (data.commit_messages && data.commit_messages[0]) ? ` - ${data.commit_messages[0]}` : '';
                                updateBannerText.textContent = `⚡ Có bản vá mới trên GitHub (Commit ${data.latest_commit || ''}${patchMsg})! Bấm Cập nhật ngay.`;
                            } else {
                                updateBannerText.textContent = `🚀 Có bản cập nhật mới v${data.remote_version || data.current_version} trên GitHub! Bấm Cập nhật ngay.`;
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
                        updateDesc.textContent = `Phát hiện trên GitHub: ${updateTitle}${commitMsg}. Bấm "Cập nhật tự động ngay" để kéo code về.`;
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
                            updateBannerText.textContent = `⚡ Có bản vá mới trên GitHub (Commit ${remoteCommitFound}: ${remoteCommitMsg})! Hãy bật Server để Cập nhật.`;
                        } else {
                            updateBannerText.textContent = `🚀 Có bản cập nhật mới v${remoteVerFound} trên GitHub! Hãy bật Server để Cập nhật.`;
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
                    textAuto.textContent = 'Cập nhật tự động ngay';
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

                if (Array.isArray(data.available_models)) {
                    CONFIG.availableModels = data.available_models;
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
                    title = `Frame ${t.frame}: ❌ CÓ ${t.error_count} LỖI BẮT BUỘC! Bấm để nhảy đến frame`;
                    badge = `<span style="font-size: 7.5px; font-weight: 900; color: #fff;">${t.error_count}</span>`;
                } else if (hasWarn) {
                    barColor = '#f59e0b'; // Vàng cam: Cảnh báo
                    barHeight = '26px';
                    title = `Frame ${t.frame}: ⚠️ ${t.warning_count} Cảnh báo. Bấm để nhảy đến frame`;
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
                outliersEl.innerHTML = '<div style="color: #16a34a; font-weight: 700; padding: 4px;">✅ Toàn bộ hình học bounding box đều chuẩn xác, không có dị tật.</div>';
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
                    gateBadge.textContent = `${gate.gate_status === 'RELEASE' ? '🟢' : (gate.gate_status === 'HOLD' ? '🟡' : '🔴')} CỬA CHẶN: ${gate.gate_status}`;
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
                            <span style="display: inline-block; margin-right: 6px; padding: 1px 4px; border-radius: 3px; font-size: 8.5px; background: ${c.passed ? '#dcfce7' : '#fee2e2'}; color: ${c.passed ? '#15803d' : '#b91c1c'}; border: 1px solid ${c.passed ? '#86efac' : '#fca5a5'};">
                                ${c.passed ? '✓' : '✗'} ${c.name}: <strong>${c.actual}</strong> (${c.target})
                            </span>
                        `).join('');

                        contractHtml = `<div style="margin-top: 6px; padding-top: 5px; border-top: 1px dashed ${gate.badge_color}66; font-size: 9.5px;">` +
                            `📜 <strong>Hợp đồng:</strong> ${dc.title} (v${dc.version}) &bull; ` +
                            `<span style="font-weight: 800; color: ${dc.is_compliant ? '#16a34a' : '#ef4444'};">${dc.is_compliant ? '✅ TUÂN THỦ' : '❌ VI PHẠM SLA'}</span>` +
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
                        rareBox.innerHTML = `⚠️ <strong>Cảnh báo lớp hiếm (&lt;1%):</strong> ${t2.rare_classes.join(', ')}. Nguy cơ mô hình không học đủ mẫu.`;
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
                            <button type="button" class="autocvat-qa-jump-btn" data-frame="${item.frame}" style="padding: 2px 6px; font-size: 9px; font-weight: 800; background: #e0f2fe; color: #0369a1; border: 1px solid #0284c7; border-radius: 3px; cursor: pointer; white-space: nowrap;">
                                🔍 Xem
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
                    queueList.innerHTML = `<div style="text-align: center; color: #16a34a; font-weight: 700; padding: 8px;">🎉 Tuyệt vời! Không có frame nào có rủi ro hoặc vi phạm trong Job này.</div>`;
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

            alert(`🎉 Tự chữa lành hoàn tất! Đã thực hiện ${healData.total_fixes} thao tác sửa an toàn trên toàn Job.\n\nFile kiểm toán 'fixes_audit.csv' đã được tự động tải về máy.`);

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
                gateBadge.textContent = `${g.gate_status === 'RELEASE' ? '🟢' : (g.gate_status === 'HOLD' ? '🟡' : '🔴')} CỬA CHẶN MÔ HÌNH: ${g.gate_status}`;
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
                        <span style="display: inline-block; margin-right: 6px; padding: 1px 4px; border-radius: 3px; font-size: 8.5px; background: ${c.passed ? '#dcfce7' : '#fee2e2'}; color: ${c.passed ? '#15803d' : '#b91c1c'}; border: 1px solid ${c.passed ? '#86efac' : '#fca5a5'};">
                            ${c.passed ? '✓' : '✗'} ${c.name}: <strong>${c.actual}</strong> (${c.target})
                        </span>
                    `).join('');

                    contractHtml = `<div style="margin-top: 6px; padding-top: 5px; border-top: 1px dashed ${g.badge_color}66; font-size: 9.5px;">` +
                        `📜 <strong>Hợp đồng:</strong> ${dc.title} (v${dc.version}) &bull; ` +
                        `<span style="font-weight: 800; color: ${dc.status === 'COMPLIANT' ? '#16a34a' : '#ef4444'};">${dc.status === 'COMPLIANT' ? '✅ TUÂN THỦ' : '❌ VI PHẠM SLA'}</span>` +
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
                                    <button type="button" class="autocvat-qa-worst-jump-btn" data-frame="${fNum}" style="padding: 1px 6px; font-size: 8.5px; font-weight: 700; background: #fee2e2; color: #991b1b; border: 1px solid #f87171; border-radius: 3px; cursor: pointer;">
                                        🔍 Frame ${fNum}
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
                        contractSummaryEl.innerHTML = `✅ <strong>${resData.info.title || f.name}</strong> (v${resData.info.version || '1.0'}) &bull; Lỗi &le; ${resData.quality_sla.max_error_rate_pct}% | Cảnh báo &le; ${resData.quality_sla.max_warning_rate_pct}%`;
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

    // Lắng nghe chuyển đổi Chế độ con (Sub-tabs) trong Tab Kiểm thử
    const btnModeJob = document.getElementById('autocvat-qa-btn-mode-job');
    const btnModeGolden = document.getElementById('autocvat-qa-btn-mode-golden');
    const viewJob = document.getElementById('autocvat-qa-view-job');
    const viewGolden = document.getElementById('autocvat-qa-view-golden');

    if (btnModeJob && btnModeGolden && viewJob && viewGolden) {
        btnModeJob.addEventListener('click', () => {
            btnModeJob.style.background = '#fbbf24';
            btnModeJob.style.color = '#000000';
            btnModeJob.style.fontWeight = '800';
            btnModeJob.style.borderColor = '#000000';

            btnModeGolden.style.background = '#ffffff';
            btnModeGolden.style.color = '#475569';
            btnModeGolden.style.fontWeight = '700';
            btnModeGolden.style.borderColor = '#000000';

            viewJob.style.display = 'block';
            viewGolden.style.display = 'none';
        });

        btnModeGolden.addEventListener('click', () => {
            btnModeGolden.style.background = '#fbbf24';
            btnModeGolden.style.color = '#000000';
            btnModeGolden.style.fontWeight = '800';
            btnModeGolden.style.borderColor = '#000000';

            btnModeJob.style.background = '#ffffff';
            btnModeJob.style.color = '#475569';
            btnModeJob.style.fontWeight = '700';
            btnModeJob.style.borderColor = '#000000';

            viewGolden.style.display = 'block';
            viewJob.style.display = 'none';
        });
    }

    const btnScanJob = document.getElementById('autocvat-btn-qa-scan-job');
    if (btnScanJob) btnScanJob.addEventListener('click', () => runLiveJobAutoQCAudit());

    const btnJobHeal = document.getElementById('autocvat-btn-qa-job-heal');
    if (btnJobHeal) btnJobHeal.addEventListener('click', () => executeLiveJobSelfHealing());

    const btnJobAuditCsv = document.getElementById('autocvat-btn-qa-job-audit-csv');
    if (btnJobAuditCsv) btnJobAuditCsv.addEventListener('click', () => downloadLatestJobAuditCsv());

    document.querySelectorAll('.autocvat-tab-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const targetTab = btn.getAttribute('data-tab');
            if (!targetTab) return;
            document.querySelectorAll('.autocvat-tab-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');

            ['annotate', 'compare', 'qa', 'labels', 'settings'].forEach(t => {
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
    btnRefreshCvat.addEventListener('click', () => {
        const jobId = getJobIdFromUrl();
        fetchCvatJobLabels(jobId);
        triggerCvatCanvasRefresh();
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
