**Có thể dùng model khác, và tôi khuyên tiếp tục phát triển trên AutoCVAT hiện có.** Hướng phù hợp nhất là dùng AutoCVAT làm công cụ thao tác với CVAT, còn phần đánh giá chất lượng, ước lượng công sửa và điều phối của M31 được xây thành một module riêng, có thể thay detector.

Tôi cần đính chính một điểm trong kế hoạch trước: tôi đã suy luận quá sớm từ workspace A-005 rằng nhóm cần xây ứng dụng từ đầu. Sau khi kiểm tra `VINAI/autotools/AutoCVAT`, tôi thấy bạn đã có nền tảng đáng kể. Vì vậy, phần kế hoạch xây mới giao diện/API cần điều chỉnh để tận dụng công cụ này.

Phân tích dưới đây dựa trên mã nguồn cục bộ và tài liệu chính thức của các model. Tôi chưa chạy benchmark detector hay thử toàn bộ luồng CVAT, nên chưa thể kết luận model nào cho kết quả tốt nhất trên máy và dữ liệu của nhóm.

**1. Không bị giới hạn ở YOLO11; cần phân biệt kiến trúc model và bộ weights**

Một model mới hơn có thể có kiến trúc tốt hơn, nhưng **weights đã học đúng dữ liệu và đúng bộ nhãn** thường quyết định khả năng sử dụng ngay.

Ví dụ, với bài toán detection của BDD100K:

- Model cần phân biệt đúng các lớp như `pedestrian`, `rider`, `traffic sign`.
- Weights COCO không tương ứng hoàn toàn với bộ nhãn BDD100K. Đổi tên lớp trong file cấu hình không tạo ra khả năng phân biệt mà model chưa học.
- Một checkpoint đã huấn luyện trên BDD100K có thể hữu ích hơn một model mới chỉ có weights COCO. BDD100K có [model zoo detection chính thức](https://github.com/SysCV/bdd100k-models/blob/main/det/README.md) để đối chiếu.

Do đó, giới hạn “pre-label 7 lớp, hoàn thiện thủ công 3 lớp” trong kế hoạch trước là **phương án dự phòng cho checkpoint đang giả định**, không phải giới hạn bắt buộc của M31.

Các lựa chọn tôi đề xuất:

| Lựa chọn | Vai trò phù hợp | Đánh giá cho nhóm |
|---|---|---|
| **YOLO11 đang có** | Baseline để so sánh | Giữ lại, xác minh weights và nhãn thực tế |
| **YOLO26n hoặc YOLO26s** | Ứng viên detector chính mới | Nên thử đầu tiên vì gần với hệ sinh thái AutoCVAT hiện tại |
| **Checkpoint đã học BDD100K 10 lớp** | Giảm khoảng cách về dữ liệu và bộ nhãn | Ưu tiên kiểm tra khả năng tích hợp, nguồn và tập huấn luyện |
| **RF-DETR Nano/Small** | Đối chứng khác kiến trúc | Thử sau khi baseline hoạt động; cần thêm adapter và đo CPU |
| **YOLOE26 đang có trong tool** | Gợi ý hoặc kiểm tra bổ sung một số đối tượng | Tận dụng có chọn lọc, chưa coi là detector BDD10 đã kiểm chứng |

YOLO26 đã được phát hành, hỗ trợ huấn luyện và triển khai trong Ultralytics. Tài liệu chính thức báo cáo cải thiện CPU cho bản nano trong điều kiện benchmark cụ thể; điều đó chưa bảo đảm bản lớn hơn hoặc cấu hình của nhóm sẽ nhanh hơn. Vì thế tôi ưu tiên thử **n/s**, rồi đo trực tiếp trên ảnh BDD100K. [Tài liệu YOLO26](https://docs.ultralytics.com/models/yolo26/)

RF-DETR là lựa chọn đáng cân nhắc nếu nhóm muốn đối chiếu với một họ model khác, có hỗ trợ fine-tune. Tuy nhiên, tên “Nano” không đủ để suy ra phù hợp CPU; cần đo bộ nhớ, độ trễ và chi phí tích hợp thực tế. [Kho RF-DETR chính thức](https://github.com/roboflow/rf-detr)

Đáng chú ý, AutoCVAT của bạn đã có `yoloe-26s-seg-pf.pt` và mã gọi YOLOE26. Bạn đã sử dụng một họ model mới hơn trong một nhánh chức năng. Nhưng nhánh RoadScene hiện tập trung vào một số đối tượng đường bộ, chưa chứng minh đáp ứng đầy đủ detection BDD10. YOLOE hỗ trợ open-vocabulary; khả năng gọi tên nhiều loại đối tượng vẫn cần được kiểm chứng với quy tắc nhãn BDD100K. [Tài liệu YOLOE](https://docs.ultralytics.com/models/yoloe/)

**Khuyến nghị thực tế:** giữ YOLO11 làm mốc, thử YOLO26n/s, và kiểm tra checkpoint BDD10 hiện có hoặc tải được. Chỉ mở thêm RF-DETR khi ba bước này chưa cho lựa chọn đạt yêu cầu.

**2. Cách chọn model phải phục vụ công việc gán nhãn**

Mục tiêu của bạn là triển khai công cụ hỗ trợ gán nhãn. Vì vậy, chọn model chỉ theo mAP sẽ thiếu một phần quan trọng: **con người mất bao lâu để sửa đầu ra đó?**

Tôi đề xuất đánh giá trên một tập lựa chọn model riêng, có ảnh ban ngày, ban đêm, đối tượng nhỏ và cảnh đông; giữ tập test cuối độc lập.

| Tiêu chí | Ý nghĩa triển khai |
|---|---|
| AP và recall theo lớp | Phát hiện lớp nào yếu, tránh điểm tổng che khuất |
| Số đối tượng bị bỏ sót | Người gán nhãn thường phải tự tìm và bổ sung |
| Số hộp thừa, sai lớp, lệch hộp | Phản ánh lượng thao tác sửa |
| Thời gian xử lý mỗi ảnh trên CPU/GPU thực tế | Kiểm tra luồng có dùng được hay không |
| Thời gian con người hoàn thiện nhãn | Thước đo trực tiếp giá trị của pre-label |
| Chi phí bộ nhớ, cài đặt và phục hồi lỗi | Quyết định khả năng bàn giao cho thành viên khác |

Khi so sánh, cần dùng cùng ảnh, cùng quy tắc nhãn và ghi rõ độ phân giải, thiết bị, ngưỡng confidence. Nếu một model chỉ hỗ trợ 7 lớp còn model khác hỗ trợ 10 lớp, phải báo cáo cả kết quả trên phần lớp chung và kết quả toàn bộ nhiệm vụ.

Một lưu ý về dữ liệu: nếu dùng checkpoint đã học trên BDD100K train, không được lấy ngẫu nhiên ảnh từ chính tập đó rồi gọi là test độc lập. Cần đối chiếu nguồn checkpoint và khóa các tập chưa được dùng để huấn luyện hoặc chọn cấu hình.

**3. AutoCVAT hiện tại đáng tái sử dụng đến mức nào?**

Qua mã nguồn, công cụ đã có:

| Thành phần | Cách tận dụng cho M31 |
|---|---|
| Server FastAPI và đường suy luận | Nơi gọi detector và trả kết quả M31 |
| Extension/widget làm việc với CVAT | Hiển thị cảnh báo, tuyến xử lý và ghi nhận thao tác |
| So sánh đầu ra hai model | Nguồn đặc trưng bất đồng nếu sau này cần |
| Audit hình học và kiểm tra annotation | Giữ làm lớp kiểm tra dữ liệu |
| Golden dataset evaluator | Nền tảng cần sửa trước khi dùng cho nghiên cứu |
| CLI và xuất annotation | Hỗ trợ chạy batch, tái lập kết quả |
| RoadScene và nhiều weights cục bộ | Tài sản sẵn có để khảo sát, tránh viết lại |

**Tôi không khuyên xây thêm một ứng dụng Streamlit độc lập làm sản phẩm chính lúc này.** Bạn đã có nơi người dùng thao tác; xây giao diện thứ hai sẽ tăng công đồng bộ và có thể làm bản demo tách khỏi quy trình sử dụng thật.

Tuy nhiên, cũng không nên dồn toàn bộ M31 vào `server.py`. File này đã lớn và chứa nhiều nhiệm vụ. Nên giữ một lõi M31 độc lập để chạy được bằng batch, kiểm thử riêng và gọi qua API của AutoCVAT.

**4. Có những điểm cần sửa trước khi tin kết quả đánh giá hiện tại**

Đây là các vấn đề cụ thể tôi tìm thấy, không phải lý do để bỏ AutoCVAT.

**Sai lớp vẫn có thể được tính là dự đoán đúng.** Trong [hàm đánh giá golden dataset](C:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/server.py:3845), bước ghép prediction với ground truth xét IoU nhưng thiếu điều kiện cùng lớp.

Tôi đã chạy một kiểm chứng nhỏ, giữ nguyên hàm đánh giá và giả lập đầu ra inference:

- Ground truth: một `pedestrian`.
- Prediction: một `car`, hộp trùng hoàn toàn.
- Kết quả hiện tại: precision, recall và F1 tổng đều **100%**.

Đây là kiểm chứng logic hàm, chưa chạy detector. Theo cách đánh giá detection đúng lớp, trường hợp này phải có một false positive `car` và một false negative `pedestrian`.

**Chỉ số mang tên `mAP50` hiện chưa phải AP.** Đoạn tính tại [server.py](C:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/server.py:3894) lấy trung bình precision tại cấu hình hiện tại. Nó chưa tính diện tích đường precision–recall theo thứ hạng confidence. Cần thay bằng evaluator chuẩn hoặc đổi tên chỉ số cho đúng; chưa nên đưa số này vào slide như mAP.

**Tên model yêu cầu có thể khác model thực chạy.** Trong [hàm nạp model](C:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/server.py:830), khi thiếu weights, server có thể chuyển sang YOLO11 dự phòng. Nếu kết quả vẫn gắn tên model được yêu cầu thì benchmark sẽ sai danh tính.

Mỗi lượt chạy nghiên cứu cần lưu tối thiểu:

`model_requested`, `model_resolved`, checksum weights, phiên bản thư viện, cấu hình inference và danh sách lớp. Chế độ benchmark nên dừng khi thiếu đúng weights.

**Health score hiện tại chưa thay thế được phần M31.** Điểm audit đang dựa trên lỗi hình học, trùng hộp, vượt biên và confidence thấp. Những kiểm tra này hữu ích, nhưng một ảnh không có hộp nào vẫn có thể chứa nhiều vật thể bị bỏ sót. Vì vậy, điểm đó chưa thể được diễn giải thành xác suất nhãn đúng, nguy cơ bỏ sót hay số giây cần sửa.

Ngoài ra, endpoint `/predict_ab` đang so sánh đầu ra hai model. Nó chưa phải thí nghiệm A/B đo hiệu quả làm việc của con người.

**5. Kiến trúc nên phát triển tiếp**

Tôi đề xuất luồng sau:

```mermaid
flowchart LR
    A[CVAT + extension hiện có] --> B[AutoCVAT API]
    B --> C[Detector adapter]
    C --> D[Prediction chuẩn hóa]
    D --> E[M31: rủi ro, công sửa, điều phối]
    E --> A
    A --> F[Log thao tác và nhãn hoàn thiện]
    G[Batch CLI] --> C
    G --> E
```

Ranh giới nên rõ:

- **Detector adapter:** nhận ảnh, trả hộp, lớp, confidence và danh tính model thực chạy.
- **M31 core:** đọc prediction cùng đặc trưng hợp lệ lúc sử dụng; trả đánh giá và đề xuất tuyến xử lý.
- **AutoCVAT:** trình bày kết quả, áp dụng annotation và ghi log thao tác.
- **Evaluator:** dùng ground truth ngoại tuyến để đo chất lượng; không đưa ground truth vào quyết định lúc sử dụng.

Đầu ra M31 nên lưu cả lý do và trạng thái chưa đủ dữ liệu, thay vì luôn trả một điểm có vẻ chính xác. Ví dụ: “chưa hiệu chuẩn cho checkpoint này” hoặc “lớp này chưa được detector hỗ trợ”.

Khi đổi detector, confidence và kiểu lỗi có thể thay đổi. Vì vậy, mô hình ước lượng công sửa và các ngưỡng điều phối cần được kiểm tra, hiệu chuẩn lại theo phiên bản detector.

Với CPU, Colab hoặc Kaggle, có thể huấn luyện và chạy batch trên cloud rồi đưa weights hoặc prediction về máy dùng AutoCVAT. Cách này giảm phụ thuộc vào việc GPU phải sẵn có trong lúc demo. Tài nguyên Colab có giới hạn và có thể thay đổi, nên cần kiểm tra thời gian chạy trước khi cam kết lịch fine-tune. [Colab FAQ](https://research.google.com/colaboratory/faq.html)

**6. Phần đóng góp M31 cần tách rõ khỏi chức năng AutoCVAT đã có**

Nếu chỉ đưa model mới vào tool rồi xuất nhãn, rất khó chứng minh giá trị riêng của đề tài.

Phần nên tập trung là:

1. Ước lượng nguy cơ đầu ra cần sửa, đặc biệt trường hợp bỏ sót.
2. Ước lượng lượng công sửa; chỉ tuyên bố theo giây khi có dữ liệu thời gian thực.
3. Điều phối mức hỗ trợ hoặc rà soát dựa trên các ước lượng đó.
4. Chứng minh người dùng hoàn thiện nhãn nhanh hơn mà chất lượng vẫn đạt yêu cầu.

Pilot phù hợp nên có ba điều kiện:

| Điều kiện | Mục đích |
|---|---|
| Gán nhãn thủ công | Mốc chi phí ban đầu |
| AutoCVAT với pre-label thông thường | Đo lợi ích của detector và công cụ hiện có |
| AutoCVAT + M31, dùng cùng detector | Đo phần cải thiện do M31 |

Nếu vừa thay detector vừa thêm M31 rồi so với bản cũ, sẽ khó biết phần nào tạo ra cải thiện. Cần cân bằng độ khó ảnh và thứ tự thực hiện, tránh để người dùng nhớ cùng một ảnh giữa các lượt.

**7. Kế hoạch triển khai nên thay đổi thế nào?**

Với mốc bàn giao 10/12 đang ghi trong tài liệu, thứ tự ưu tiên nên là:

| Ưu tiên | Công việc | Điều kiện hoàn thành |
|---|---|---|
| 1 | Chốt phiên bản AutoCVAT chạy được và weights thực tế | Một luồng ảnh → prediction → CVAT → export chạy thành công |
| 2 | Sửa danh tính model và evaluator | Các ca sai lớp, thiếu hộp, thừa hộp được tính đúng |
| 3 | Chọn detector từ danh sách ngắn | Có benchmark và quyết định theo dữ liệu |
| 4 | Tích hợp M31 tối thiểu vào tool | Chạy được từ ảnh thật đến đề xuất xử lý và log |
| 5 | Thu dữ liệu công sửa, hiệu chuẩn và Pilot | Có log gốc, tập độc lập và so sánh công bằng |
| 6 | Hoàn thiện tài liệu, đóng gói | Thành viên khác chạy lại được |

Công xây giao diện/API mới nên chuyển sang sửa các điểm nền tảng, tích hợp M31 và đo thực nghiệm. Fine-tune chỉ nên đi vào đường bắt buộc sau khi thử ngắn chứng minh đủ tài nguyên và thời gian; không để nó chặn toàn bộ sản phẩm.

**Lựa chọn tôi khuyên chốt là: tiếp tục AutoCVAT, tách lõi M31, giữ YOLO11 làm baseline và thử YOLO26n/s cùng checkpoint BDD10 đã xác minh.** Việc cần ưu tiên trước khi nâng cấp model là sửa evaluator và ghi đúng model thực chạy. Như vậy nhóm vừa tận dụng được công cụ đã phát triển, vừa có cơ sở chứng minh M31 mang lại lợi ích thực tế.

Trong lượt này tôi đã kiểm tra và phân tích; **chưa sửa mã AutoCVAT hoặc cập nhật lại bộ kế hoạch R1 theo hướng tích hợp này**.