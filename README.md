# Resum Annotation Studio — Local workstation (v0.3)

Một lần gán nhãn CV → các bộ dữ liệu **YOLO Layout Detection, NER, Item Detection và Reading Order**.
Công cụ chạy bằng FastAPI + HTML/CSS/JavaScript, lưu dữ liệu trên máy, không gọi dịch vụ AI đám mây.
Không cần Node.js, GPU hoặc tài khoản. Đây là prototype cho một người dùng, không mở cổng qua LAN.

## 1. Cài đặt Windows

1. Cài Python 3.10+ (khuyến nghị 3.11/3.12). Giải nén toàn bộ thư mục.
2. Mở Command Prompt hoặc PowerShell tại thư mục.
3. Double-click `start.bat` hoặc chạy các lệnh sau:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py
```

Mở **http://127.0.0.1:8765** trong Edge/Chrome. Lần đầu cần Internet để cài Python packages nếu chưa có. Sau khi cài xong, xử lý local không cần Internet.
Nếu dùng chung venv Resum đã có các dependency tương thích, có thể gọi Python từ venv đó để chạy server.py.

### OCR ảnh bằng Tesseract

Cài Tesseract trên Windows, gồm language pack **vie** và **eng**. Thêm thư mục chứa tesseract.exe vào PATH hoặc đặt biến môi trường:

```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
& $env:TESSERACT_CMD --list-langs
.\.venv\Scripts\python.exe server.py
```

Kiểm tra phải có vie và eng để OCR tiếng Việt/Anh. Nếu cài trước rồi, tool sẽ tự phát hiện executable trong PATH.
Không cần OCR engine để trích xuất text layer trong PDF có chữ. Auto ưu tiên text layer; nếu vùng không có text sẽ gọi Tesseract. Chọn "Tesseract (ảnh)" để OCR lại vùng PDF scan hoặc vùng text layer lỗi. Có thể nhập văn bản thủ công nếu OCR chưa cài.
Tesseract là phần mềm riêng, không đóng gói cùng ZIP.

## Cập nhật v0.3 cho workspace 1154 CV

### A. OCR tiếng Việt trên Windows (bắt buộc cho ảnh)

1. Giải nén v0.3, chạy **setup-ocr.bat** (hoặc `powershell -File setup-ocr.ps1`).
2. Script tìm Tesseract trong PATH, Program Files và LocalAppData. Nếu chưa có, nó yêu cầu winget cài gói UB-Mannheim.TesseractOCR. Nếu winget không có, cài thủ công theo https://tesseract-ocr.github.io/tessdoc/Installation.html.
3. Script tải eng/vie/osd từ kho chính thức tessdata_fast (https://tesseract-ocr.github.io/tessdoc/Data-Files) vào thư mục tessdata cạnh source. Kiểm tra bằng --list-langs. Cần Internet trong bước setup; không gửi CV lên mạng. Không tải lại nếu gói đã tồn tại.
4. Chạy start.bat hoặc start-models.bat. Bấm **Kiểm tra lại**: OCR phải hiện vie, eng và /api/config phải có ocr_available:true. Nếu Tesseract ở vị trí tùy chỉnh, đặt TESSERACT_CMD bằng đường dẫn exe đầy đủ. RESUM_TESSDATA_DIR có thể trỏ thư mục language pack khác.
5. Chọn auto hoặc Tesseract; engine PDF text layer trên ảnh sẽ báo rõ lỗi. Nếu chỉ có eng thì UI hiển thị thiếu vie, không tự giả vờ đọc tiếng Việt.

Linux: cài tesseract-ocr, tesseract-ocr-vie và tesseract-ocr-eng bằng package manager của hệ điều hành; chạy tesseract --list-langs. Backend test tại đây có eng, chưa có vie; setup Windows chưa được chạy trên máy người dùng.

### B. Trích xuất và co box theo chữ

- PDF text layer: lấy tọa độ word, gom line fragment cùng hàng theo y, sắp x, sắp các hàng theo y. Với CV đa cột, chia vùng/item trước.
- OCR: dùng Tesseract TSV word bbox; cùng thuật toán sắp hàng như PDF. Giữ text_raw, text đã chuẩn hóa, lines và tight_bbox trong kết quả OCR.
- Bỏ ký tự ẩn zero-width, chuẩn hóa NFC; nối dòng thận trọng nếu cùng block/paragraph, gần nhau, indent tương tự, từ đầu dòng tiếp theo viết thường. Có checkbox tắt nối dòng. Không đảm bảo mọi dòng ngắt đều phát hiện.
- Nút Co box theo chữ đề xuất bbox bao chữ + 3px padding, giới hạn trong bbox gốc. Xác nhận mới thay box, giữ text và nhãn; cần duyệt lại. Nếu box cha có item thì co theo union item.
- Đã kiểm tra trên CV_1: công ty và địa điểm cùng hàng trước chức danh và thời gian; hai dòng mô tả dài được nối đúng.

### C. Pre-annotation YOLO + PhoBERT-CRF (checkpoint KLTN)

Studio dùng chính checkpoint và module `ner.predict.CACHE` trong repository Resum, không đóng gói model giả. Kết nối dựa theo API của repo được đọc khi làm bản này.
1. Cần bản clone Resum trên máy, cài đầy đủ dependencies, có checkpoint YOLO và NER, có tokenizer/config PhoBERT trong cache local. Dùng cùng venv Resum, cài thêm requirements.txt của Studio nếu thiếu FastAPI/PyMuPDF/Pillow.
2. Chạy **start-models.bat**, nhập đường dẫn repo và Python của venv Resum nếu cần. Mặc định dùng `models/finetune.pt` nếu tồn tại, nếu không dùng `models/v5/yolo11s_coco.pt`; NER `models/ner.pt`. Có thể ép RESUM_YOLO_WEIGHTS, RESUM_NER_WEIGHTS, RESUM_DEVICE=cpu (hoặc cuda:0 nếu GPU phù hợp). Chỉ dùng checkpoint tin cậy do bạn quản lý.
3. UI hiển thị tình trạng tìm thấy trọng số/dependencies; còn cần inference thật để xác nhận tương thích. Cache local load một lần, reload khi file weights đổi. Inference bật offline cho HuggingFace. Nếu cache model chưa có, chuẩn bị bằng workflow Resum trước, không đưa CV lên mạng.
4. **Gợi ý YOLO + NER** trên trang hiện tại: YOLO dự đoán layout, sắp theo reading_order của Resum, đọc text từng box, NER nhận span theo section legacy map. Duyệt và xác nhận trước khi nhận proposal, không ghi trực tiếp dữ liệu.
5. **Gợi ý NER**: dùng text đang sửa và giữ box/nhãn cũ; không ghi đè thực thể trùng/chồng lấn hoặc box đã xác minh. NER chưa đọc text nếu text rỗng, hãy OCR trước.
6. YOLO 9 lớp chỉ dự đoán được 9 lớp đã train; không tự tách PROJECT/LANGUAGE/CERTIFICATION hoặc EXPERIENCE_ITEM. Người duyệt tách/gắn nhãn chi tiết; model 13 lớp (nếu có) giữ tên lớp gốc. Không giả định CRF score là xác suất. Model thiếu/trục trặc báo lỗi, không tạo dummy.
7. Đã test đường dẫn API bằng mock model output; chưa có checkpoint thực tế để chạy inference trên máy thử nghiệm này. Nút Gợi ý cần kiểm tra với checkpoint trên PC của bạn.

### D. Tìm kiếm và vòng huấn luyện

- API /api/docs?q=CV_moi&status=pending&offset=0&limit=50 trả object items,total,workspace_total,counts. Metadata được cache theo mtime/size project.json. /api/next-pending?after=ID&q=... chọn CV tiếp theo chưa hoàn tất theo tên tự nhiên, gồm chưa làm và đang làm. UI có bộ lọc, tìm tên, phân trang; nút tiếp theo lưu trước khi chuyển.
- Các CV lưu và duyệt đầy đủ được đưa vào danh sách /api/training-ready ngay, có document id + revision. CV sửa lại và chưa duyệt không còn sẵn sàng train. Nút Xuất tất cả đã duyệt tạo snapshot ZIP; annotation mới không tự cập nhật checkpoint đang chạy.
- Export dùng spool tệp tạm sau 32 MB để hạn chế RAM khi nhiều CV, vẫn cần dung lượng đĩa cho ZIP và ảnh. schema/labels.json thống nhất lớp mặc định, mapping và schema từng CV.
- Điền split_template.csv trong ZIP (document_id,name,template_group,split), lưu thành split.csv cố định (train/dev/test). Nhóm CV cùng template/họ tài liệu trong cùng split. Sau mỗi đợt review, xuất reviewed ZIP và chạy:
```powershell
python prepare_round.py --zip resum-dataset.zip --split split.csv --out rounds/round_001
```
Script kiểm tra mỗi CV có assignment, nhóm template không rò rỉ, duplicate hash khi có SHA256, và chỉ lấy reviewed; tạo YOLO data.yaml + NER split. Không tự train, không ghi đè checkpoint. Giữ file split cố định.
- Ví dụ train thử trong repo Resum (điều chỉnh đường dẫn tuyệt đối):
```powershell
python -m ner.train --train C:\rounds\round_001\ner_train.json --test C:\rounds\round_001\ner_dev.json --out C:\rounds\models\ner_round_001 --wseg
```
Resum tự carve validation từ train theo template_group; ở vòng lặp dev được dùng làm acceptance set, không dùng locked test để tune. --wseg yêu cầu VnCoreNLP đã setup, bỏ cờ nếu checkpoint/experiment không dùng. YOLO: `yolo detect train model=<checkpoint> data=<round>/yolo/data.yaml project=<new_experiment_folder>` (thiết lập tham số train giống KLTN). Sau đánh giá, chỉ đổi đường dẫn weights khi nghiệm thu. Giữ version cũ để rollback. Không tự train mỗi CV vì tốn tài nguyên và dễ overfit; sử dụng vòng phản hồi batch.
## 2. Workflow gán nhãn phân cấp

1. **Nhập PDF / ảnh**. Chọn đúng tài liệu và trang.
2. **Vẽ box** để tạo một section lớn (EXPERIENCE, EDUCATION, SKILLS...). Chọn nhãn layout.
3. Chọn section EXP rồi bấm **+ Item**; vẽ mỗi kinh nghiệm trong box cha. Chọn EXPERIENCE_ITEM. Làm tương tự cho EDUCATION_ITEM. Chỉ hỗ trợ 2 cấp.
4. Nếu đã có nhiều box, chọn **Box cha** để gán box lá vào section chứa nó. Box con phải nằm hoàn toàn trong box cha. Muốn xóa cha, chuyển hoặc xóa các box con trước.
5. Nếu cha đã có text/NER khi tạo item đầu tiên, Studio yêu cầu xác nhận lưu text và nhãn cũ dưới dạng tham chiếu. Dữ liệu huấn luyện chỉ lấy text/NER của box lá (box không có con), tránh trùng nội dung. Khi bỏ hết item, có thể khôi phục tham chiếu. Nội dung nằm ngoài các item phải được bổ sung thành box lá thích hợp trước khi duyệt.
6. Có thể kéo/resize box, chỉnh tọa độ pixel, **Tách box ngang** (tại trung điểm; lưu text cũ làm tham chiếu), **Gộp box kế** (hai box lá kế tiếp cùng nhãn và cha; nối text, dịch offset). Ctrl+Z hoàn tác.
7. Dùng ↑ ↓ để sắp xếp các box cùng cấp theo reading order. Số 3.1, 3.2 nghĩa là item trong section số 3. **Sắp xếp Y/X** chỉ là đề xuất hình học, không hiểu CV đa cột; kiểm tra lại thứ tự.
8. Bấm **Đọc text vùng này** hoặc **OCR các box lá**. PDF text layer và Tesseract TSV ưu tiên sắp dòng theo tọa độ, không dùng thứ tự gốc của PDF. Với layout phức tạp, chia nhỏ item và chỉnh text. Nếu trích xuất lại OCR khác text, có xác nhận trước khi thay; nhãn cũ của vùng bị xóa nếu thay toàn bộ.
9. Sửa text, bôi đen thực thể, chọn nhãn, **Gán nhãn**. Khi sửa đoạn text, nhãn nằm ngoài vùng thay đổi được dịch offset và giữ lại nếu vẫn khớp; nhãn đụng đoạn sửa bị bỏ. Kiểm tra lại. Có thể đổi nhãn thực thể ngay trong danh sách hoặc bấm thực thể để chọn lại đoạn.
10. **Chỉnh JSON vùng**: sửa label/bbox/text/entities; đổi parent bằng selector Box cha. JSON offsets theo Unicode code point, start inclusive/end exclusive.
11. Xác minh từng vùng, sau đó **Xác nhận trang đầy đủ**, lưu phiên bản và xuất dataset. Chỉ xuất trang/tài liệu đã duyệt.

## 3. Schema nhãn và import

**Quản lý nhãn** mở editor JSON schema của tài liệu. Có 4 trường:
- sections: lớp layout cấp section, mặc định 13 nhãn.
- items: lớp item cấp 2, mặc định 7 nhãn.
- entities: nhãn NER, mặc định 15 nhãn. Có thể thêm TOOL, LANGUAGE, LOCATION... nếu quy định gán nhãn thống nhất.
- legacy_map: mỗi section phải ánh xạ tới một trong 9 class Resum gốc.

Ví dụ thêm PORTFOLIO vào sections và `"PORTFOLIO": "OTHER"` vào legacy_map. Đổi nhãn trong box bằng dropdown trước khi bỏ nhãn đang dùng. Để đổi tên lớp đang dùng: thêm lớp mới, đổi từng vùng/thực thể rồi xóa lớp cũ. Schema theo từng tài liệu; nên thống nhất schema cho cả dự án trước khi train. Backend kiểm tra nhãn và quan hệ trước khi lưu. Giữ nguyên mapping 9 lớp cũ khi cần inference bằng checkpoint hiện có.

**Nhập JSON** sau khi mở PDF/ảnh gốc:
- JSON master phân cấp `pages[].regions` + `pages[].items` (ví dụ CV_1-ResumNER.json).
- JSON dự đoán Resum `pages` + `regions` top level.
- JSON review của Studio (object hoặc mảng projects), chọn đúng tài liệu.
- So kích thước trang, scale bbox về pixel; nếu có SHA256, kiểm tra trùng file gốc. Với JSON không có hash phải kiểm tra ảnh thủ công.
- Giữ các entity span hợp lệ, text thô, lịch sử, parent ID. Parent text/NER trùng được lưu làm tham chiếu; tất cả region chuyển về chưa duyệt.
- Thử ngay với `samples/sample_cv.pdf` rồi import `samples/sample_cv-annotations.json`. Đây là dữ liệu giả lập, không chứa CV thật của người dùng.

## 4. Dataset đầu ra

```text
layout/                 # YOLO 9 lớp cũ, chỉ box cha/section
layout_fine/            # YOLO section chi tiết + nhãn tùy chỉnh
layout_items/           # YOLO box con (item), bỏ trang không có item
ner/tasks.json          # Label Studio span, section mapped 9 lớp
ner/segments.json       # text / entities riêng từng box lá, parent_id
ner/classes.json        # nhãn entity trong batch export
reading_order/pages.json # node, parent_id, bbox, sibling order + next_edges
review/projects.json    # master JSON sau duyệt, schema, raw OCR, lịch sử
manifest.json
```

Class IDs trong `layout/classes.txt` cố định: NAME, CONTACT, SUMMARY, EDUCATION, EXPERIENCE, SKILLS, ACHIEVEMENT, OTHER, JOB_TITLE. Fine và item dùng class list riêng; lưu cùng checkpoint khi train/inference. Mặc định CERTIFICATION/LANGUAGE → EDUCATION, PROJECT → EXPERIENCE, REFERENCE → OTHER. UNASSIGNED không là box YOLO dương nhưng text có thể vào NER OTHER.

File NER từng CV nối text box lá theo thứ tự section/item; span kiểm tra khớp text, có item_spans để liên kết. Box cha không lặp lại text. Section label legacy giữ tương thích loader Resum; entity mới phải được thêm vào cấu hình huấn luyện Resum trước khi train. Reading order graph có cạnh giữa các sibling kế tiếp; parent_id là quan hệ phân cấp, không tự suy relation thực thể.

**Chưa split dataset**. Chia train/dev/test theo nhóm CV/template, tránh leakage. Dataset item chỉ có các item đã gán nhãn; lọc trang đầy đủ trước khi train để tránh false negatives. Tạo YOLO data.yaml sau chia tập. Không train trực tiếp trên dataset chưa kiểm duyệt.

## 5. Nâng cấp từ v0.1

Sao lưu thư mục workspace, giải nén v0.3 sang thư mục mới, copy workspace cũ hoặc đặt biến RESUM_STUDIO_DATA trỏ đến bản sao. Studio tự dùng schema mặc định với project cũ. Lần lưu tiếp theo nâng schema lưu thành v3, giữ lịch sử revision. Không cần tạo lại các box/NER cũ. Không mở cùng workspace bằng hai phiên bản đồng thời.

## 6. Giới hạn và kiểm thử

- Local single-user, không có auth đa người dùng; không public port. Không ghi đè PDF/ảnh gốc; lưu workspace và history cục bộ.
- Chỉ hỗ trợ 2 cấp section/item, không có relation extraction model hoặc VLM; YOLO và PhoBERT-CRF có adapter local tùy chọn. Nhóm item và thứ tự là annotation do người dùng xác nhận.
- PDF text layer sắp theo dòng trong crop, vẫn có thể sai với nhiều cột/word overlap; OCR ảnh cần Tesseract + language pack. Không đảm bảo VLM.
- Bounding box dùng pixel khi chạy Studio; JSON bên ngoài có unit pt sẽ quy đổi. Không suy ra dataset gold nếu chưa duyệt.
- Test: `pip install -r requirements-dev.txt`, `python -m unittest discover -s tests -v` (11 test backend); optional Node: `node tests/test_ui_logic.js`, `node --check static/app.js`.
- Đã thử import CV_1 master JSON, save/export đủ 31 entity và không trùng text cha–con. CV thật không đóng gói kèm. Test trình duyệt trực tiếp chưa chạy được vì thiếu Chromium binary trong môi trường kiểm thử; cần kiểm tra thao tác kéo/vẽ trên Windows/Edge. OCR tiếng Việt cần kiểm thử với language pack vie.
