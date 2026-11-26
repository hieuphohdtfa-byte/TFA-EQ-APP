import re
import streamlit as st
import pandas as pd
import requests
import os
import json
import re
from datetime import datetime
import plotly.express as px
import plotly.graph_objects as go
try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False


# -----------------------------------------------------------------------------
# 🔗 KẾT NỐI VỚI GOOGLE SHEET QUA WEB APP URL
# -----------------------------------------------------------------------------
GAS_URL = "https://script.google.com/macros/s/AKfycbwYyCVKVPrIw80fR13LysE3yZz2OrZRhPlfeymEJ6j-g_GkEfWtnauvNzfKJnEQYWNeqA/exec"

# -----------------------------------------------------------------------------
# -----------------------------------------------------------------------------
# 🛠️ HÀM HỖ TRỢ CHUẨN HÓA MÃ CHUỖI, NGÀY THÁNG & TÌM KIẾM AN TOÀN TUYỆT ĐỐI
# -----------------------------------------------------------------------------
def clean_date_str(val):
    """ Chuẩn hóa mọi kiểu chuỗi ngày về dạng DD/MM/YYYY và bù trừ múi giờ Việt Nam (UTC+7) """
    if not val or pd.isna(val):
        return ""
    raw_s = str(val).strip()
    if "T" in raw_s and "Z" in raw_s:
        try:
            iso_clean = raw_s.replace("Z", "+00:00")
            dt_utc = datetime.fromisoformat(iso_clean)
            ts = dt_utc.timestamp() + 7 * 3600
            dt_vn = datetime.fromtimestamp(ts)
            return dt_vn.strftime("%d/%m/%Y")
        except Exception:
            pass
    s = raw_s.split("T")[0].split(" ")[0]
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%y"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%d/%m/%Y")
        except ValueError:
            pass
    parts = s.replace("-", "/").split("/")
    if len(parts) == 3:
        try:
            if len(parts[0]) == 4:
                return f"{int(parts[2]):02d}/{int(parts[1]):02d}/{int(parts[0]):04d}"
            else:
                return f"{int(parts[0]):02d}/{int(parts[1]):02d}/{int(parts[2]):04d}"
        except Exception:
            pass
    return s

def clean_key(val):
    """ Xóa khoảng trắng, chữ thường, bỏ .0 và chuẩn hóa số 0 ở đầu SĐT/Mã """
    if val is None or pd.isna(val):
        return ""
    s = str(val).strip().lower()
    s = s.replace(".0", "")
    if s in ["nan", "none"]:
        return ""
    if s.startswith("0") and len(s) > 1:
        s = s[1:]
    return s

def filter_df_by_clean_col(df, col_name, target_val):
    """ Lọc DataFrame không lo phân biệt hoa/thường, khoảng trắng, số 0 ở đầu hay đuôi .0 """
    if df is None or df.empty or col_name not in df.columns:
        return pd.DataFrame()
    target_clean = clean_key(target_val)
    mask = df[col_name].apply(clean_key) == target_clean
    return df[mask]

def filter_teacher_records(df, col_name, teacher_user, teacher_name=""):
    """ Lọc DataFrame theo tài khoản hoặc tên giáo viên, chống lỗi NameError """
    if df is None or df.empty or col_name not in df.columns:
        return pd.DataFrame()
    u_clean = clean_key(teacher_user)
    n_clean = clean_key(teacher_name)
    target_keys = {k for k in [u_clean, n_clean] if k}
    if not target_keys:
        return df
    mask = df[col_name].apply(lambda v: clean_key(v) in target_keys)
    return df[mask]

def is_teacher_match(val_in_df, target_teacher_user, target_teacher_name=""):
    if not target_teacher_user and not target_teacher_name:
        return True
    if target_teacher_name in ['Tất cả', 'Tất cả giáo viên', 'ALL', ''] and not target_teacher_user:
        return True
    v_clean = clean_key(val_in_df)
    if not v_clean:
        return True
    u_clean = clean_key(target_teacher_user)
    n_clean = clean_key(target_teacher_name)
    candidates = {k for k in [u_clean, n_clean] if k}
    return any(c == v_clean or c in v_clean or v_clean in c for c in candidates)

def is_student_match(val_in_df, target_student_name):
    if not target_student_name or target_student_name in ['Tất cả học sinh', 'Tất cả học sinh / Cả lớp', 'ALL', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return False
    v_str = str(val_in_df).strip()
    if not v_str:
        return False
    v_clean = clean_key(v_str)
    t_clean = clean_key(target_student_name)
    if v_clean == t_clean or v_clean in t_clean or t_clean in v_clean:
        return True
    v_sub = v_clean.replace("be", "").strip()
    t_sub = t_clean.replace("be", "").strip()
    return v_sub == t_sub or v_sub in t_sub or t_sub in v_sub

def is_term_match(val_in_df, target_term):
    if not target_term or str(target_term).strip().lower() in ["tất cả", "tất cả kỳ/tháng", "all", ""]:
        return True
    v = clean_key(val_in_df).replace(" ", "")
    t = clean_key(target_term).replace(" ", "")
    if v == t or v in t or t in v:
        return True
    digits_v = re.findall(r'\d+', v)
    digits_t = re.findall(r'\d+', t)
    if digits_v and digits_t and digits_v[0] == digits_t[0]:
        return True
    return False

def is_year_match(val_in_df, target_year):
    if not target_year or str(target_year).strip().lower() in ["tất cả", "tất cả năm học", "all", ""]:
        return True
    v = clean_key(val_in_df).replace(" ", "")
    t = clean_key(target_year).replace(" ", "")
    return v == t or v in t or t in v

def get_gas_sheet_rows(gas_data, sheet_name):
    """ Tìm và lấy danh sách dòng dữ liệu từ gas_data """
    if not isinstance(gas_data, dict):
        return []
        
    for sub_key in ["data", "result", "sheets", "payload"]:
        if sub_key in gas_data and isinstance(gas_data[sub_key], dict):
            gas_data = gas_data[sub_key]
            break

    clean_target = str(sheet_name).strip().lower().replace(" ", "").replace("_", "")
    
    for k, v in gas_data.items():
        clean_k = str(k).strip().lower().replace(" ", "").replace("_", "")
        if clean_k == clean_target or clean_k == clean_target + "s" or clean_target == clean_k + "s":
            if isinstance(v, list):
                return v
            elif isinstance(v, dict):
                return [v]
    return []

# -----------------------------------------------------------------------------
# 1. CẤU HÌNH TRANG & GIAO DIỆN TỐI ƯU CẢ TRÊN MÁY TÍNH VÀ ĐIỆN THOẠI (RESPONSIVE)
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="The FIRST Academy - Hệ Thống Quản Lý Cảm Xúc EQ",
    layout="wide",
    page_icon="☀️",
    initial_sidebar_state="expanded"
)

# Thêm CSS Tối ưu hóa đặc biệt cho Màn hình Điện thoại di động
st.markdown("""
    <style>
        .stApp { background-color: #FFFDF5; }
        .main-header {
            background: linear-gradient(135deg, #FFC107 0%, #FF9800 100%);
            padding: 18px 22px;
            border-radius: 12px;
            color: #1A1A1A;
            box-shadow: 0 4px 15px rgba(255, 193, 7, 0.25);
            margin-bottom: 20px;
        }
        .main-header h2 { color: #1A1A1A !important; font-weight: 800; margin: 0; font-size: 24px; }
        .main-header p { color: #2D2D2D; margin: 4px 0 0 0; font-size: 14px; font-weight: 500; }
        .login-card {
            background-color: #FFFFFF;
            padding: 20px 15px;
            border-radius: 16px;
            border: 2px solid #FFE082;
            box-shadow: 0 8px 20px rgba(0,0,0,0.06);
            text-align: center;
        }
        .stButton>button {
            background-color: #FFC107;
            color: #1A1A1A;
            font-weight: 700;
            border: none;
            border-radius: 10px;
            padding: 12px 20px;
            width: 100%;
            transition: all 0.3s ease;
            font-size: 15px;
        }
        .stButton>button:hover {
            background-color: #FFB300;
            color: #000000;
            box-shadow: 0 4px 12px rgba(255, 179, 0, 0.4);
        }
        section[data-testid="stSidebar"] {
            background-color: #FFF9E6;
            border-right: 1px solid #FFE082;
        }
        .info-card {
            background-color: #FFFFFF;
            padding: 20px;
            border-radius: 16px;
            border: 1px solid #FFE58F;
            box-shadow: 0 4px 12px rgba(0,0,0,0.04);
            margin-bottom: 15px;
        }
        .campus-badge {
            background-color: #FFF3C4;
            color: #8C6200;
            padding: 6px 12px;
            border-radius: 20px;
            font-weight: 600;
            font-size: 13px;
            display: inline-block;
            margin: 4px;
        }
        .note-badge {
            background-color: #E3F2FD;
            color: #0D47A1;
            padding: 4px 10px;
            border-radius: 12px;
            font-size: 12px;
            font-weight: 500;
            display: inline-block;
            margin-top: 4px;
        }

        /* 📱 TỐI ƯU HÓA RIÊNG MÀN HÌNH ĐIỆN THOẠI (< 768px) */
        @media (max-width: 768px) {
            .stApp { padding: 8px !important; }
            .main-header { padding: 14px 16px !important; text-align: center; }
            .main-header h2 { font-size: 18px !important; }
            .main-header p { font-size: 12px !important; }
            
            div[data-testid="column"] {
                width: 100% !important;
                flex: 1 1 100% !important;
                min-width: 100% !important;
                margin-bottom: 8px !important;
            }
            
            .stButton>button {
                padding: 14px 16px !important;
                font-size: 16px !important;
            }
            
            div[data-testid="stDataFrame"], div[data-testid="stDataEditor"] {
                overflow-x: auto !important;
                -webkit-overflow-scrolling: touch !important;
            }
        }
    </style>
""", unsafe_allow_html=True)

# -----------------------------------------------------------------------------
# 2. BỘ TIÊU CHÍ EQ NGUYÊN BẢN CẢ 3 KHỐI LỚP
# -----------------------------------------------------------------------------
CAMPUS_MAP = {
    "HD": "Cơ sở TFA Hà Đô (Phường Cát Lái, TP.HCM)",
    "HL": "Cơ sở TFA Him Lam (Phường Tân Hưng, TP.HCM)",
    "DBM": "Cơ sở TFA Dương Bạch Mai (Phường Chánh Hưng, TP.HCM)",
    "LVS": "Cơ sở TFA Lê Văn Sỹ (Phường Phú Nhuận, TP.HCM)",
    "TTL": "Cơ sở TFA Trần Thị Lý (Phường Hòa Cường, TP.Đà Nẵng)"
}

TFA_CLASSES = ["Pre-school (3-4 tuổi)", "Kindergarten (4-5 tuổi)", "Pre-primary (5-6 tuổi)"]
SCHOOL_YEAR_OPTIONS = ["2024 - 2025", "2025 - 2026", "2026 - 2027", "2027 - 2028"]

TFA_ROUTINES = [
    "Đón trẻ - Thể dục sáng", "Ăn sáng", "Hoạt động có chủ đích",
    "Ăn trưa", "Ăn xế", "Hoạt động chiều", "Trả trẻ", "Tình huống phát sinh"
]
EMOTION_COLS = ["Vui 😊", "Buồn 😢", "Giận 😡", "Yêu thương 🥰", "Hào hứng 🤩", "Lo lắng 😮‍💨", "Tự hào 🌟"]

LOGO_FILE = "logo.png" if os.path.exists("logo.png") else ("Logo TFA Ver2.1 .png" if os.path.exists("Logo TFA Ver2.1 .png") else "logo.png")

CRITERIA_DATA = {
    "Pre-school (3-4 tuổi)": {
        "TC1": {
            1: "Mức 1: Khóc/giận/vui nhưng không biết vì sao, không có sự kết nối giữa hành động và suy nghĩ.",
            2: "Mức 2: Trẻ chỉ nhận diện được khi cô đặt câu hỏi xác nhận trực tiếp ('Con đang buồn à?').",
            3: "Mức 3: Trẻ tự dùng từ đơn để thông báo trạng thái mà không cần cô hỏi trước ('Con buồn', 'Vui lắm').",
            4: "Mức 4: Tự nhận ra sớm trước khi bộc phát và thể hiện ra bên ngoài để tìm kiếm hỗ trợ."
        },
        "TC2": {
            1: "Mức 1: Trẻ biểu đạt cảm xúc thuần túy qua các phản ứng sinh lý (khóc, cười, la hét).",
            2: "Mức 2: Sử dụng từ vựng cảm xúc đơn lẻ ('Giận', 'Buồn', 'Vui') khi được gợi ý hoặc tự thân.",
            3: "Mức 3: Nói được câu đơn giản để định danh cảm xúc ('Con sợ quá', 'Con buồn').",
            4: "Mức 4: Trẻ diễn đạt + chỉ ra nguyên nhân bằng ngôn ngữ logic sơ khai."
        },
        "TC3": {
            1: "Mức 1: Phản ứng tiêu cực kéo dài > 5 phút và khó bị tác động bởi lời nói của cô.",
            2: "Mức 2: Bình tĩnh lại khi có sự can thiệp trực tiếp (khi cô ôm / trấn an).",
            3: "Mức 3: Nghe theo hướng dẫn, nhắc nhở nhẹ nhàng của cô để tự lấy lại bình tĩnh.",
            4: "Mức 4: Trẻ biết tự tìm các 'góc bình tĩnh' tự an toàn mà không cần cô can thiệp."
        },
        "TC4": {
            1: "Mức 1: Thờ ơ khi thấy bạn khác đang khóc, đau hoặc gặp khó khăn.",
            2: "Mức 2: Tạm dừng hoạt động để quan sát khi bạn có biểu hiện cảm xúc mạnh.",
            3: "Mức 3: Thực hiện các cử chỉ an ủi sơ khai (vuốt lưng, chia sẻ đồ chơi) với bạn.",
            4: "Mức 4: Chủ động kết nối giúp bạn giải tỏa / rủ bạn chơi chung để bạn hết buồn."
        },
        "TC5": {
            1: "Mức 1: Phụ thuộc hoàn toàn vào không khí lớp, dễ bùng nổ khi có thay đổi.",
            2: "Mức 2: Phụ thuộc vào sự an toàn quen thuộc, rụt rè khi môi trường thay đổi.",
            3: "Mức 3: Ổn định trong môi trường quen thuộc, thích nghi có điều kiện.",
            4: "Mức 4: Ít bị ảnh hưởng tiêu cực, duy trì được tâm trạng dù môi trường thay đổi."
        },
        "TC6": {
            1: "Mức 1: Có cơ chế phòng vệ, lảng tránh ánh mắt, tiếp tục khóc khi cô dỗ.",
            2: "Mức 2: Dịu lại 'nghe' cô nói nhưng chưa 'hiểu' hoặc chưa sẵn sàng làm theo.",
            3: "Mức 3: Hợp tác sau khi được công nhận, sẵn sàng thực hiện các yêu cầu đơn giản.",
            4: "Mức 4: Tự giải tỏa được tâm lý, chủ động tìm cô khi cần hỗ trợ."
        }
    },
    "Kindergarten (4-5 tuổi)": {
        "TC1": {
            1: "Mức 1: Nói được cảm xúc nhưng chưa giải thích được lý do ('Con không thích').",
            2: "Mức 2: Xác nhận được lý do khi cô gợi ý câu hỏi nguyên nhân - kết quả.",
            3: "Mức 3: Chủ động sử dụng câu ghép để giải thích trạng thái ('Con buồn vì bạn không chơi cùng').",
            4: "Mức 4: Nhận ra sớm cảm xúc, thông tin đến cô tự điều chỉnh hành vi trước khi bộc phát."
        },
        "TC2": {
            1: "Mức 1: Ổn định, kiểm soát các hành động bản năng (đánh, ném, khóc, hét).",
            2: "Mức 2: Tự gọi tên chính xác cảm xúc bằng câu đơn ngắn rõ ràng từ 2-3 từ.",
            3: "Mức 3: Nhận định được mối quan hệ giữa sự việc và trạng thái tâm lý ('Con buồn vì thua').",
            4: "Mức 4: Biểu đạt cảm xúc kèm mong muốn / giải pháp cụ thể để thay đổi tình huống."
        },
        "TC3": {
            1: "Mức 1: Hành vi bộc phát kéo dài, im lặng hậm hực quay đi.",
            2: "Mức 2: Phối hợp điều chỉnh khi cô hướng dẫn (hít thở, uống nước, rửa mặt).",
            3: "Mức 3: Chủ động tự điều chỉnh và dùng lời nói tự khích lệ ('Cố lên', 'Mình làm được').",
            4: "Mức 4: Chủ động tách khỏi nguồn xung đột, tự khôi phục sự tự tin để tiếp tục hoạt động."
        },
        "TC4": {
            1: "Mức 1: Nhận biết trạng thái vui, buồn, giận của bạn qua nét mặt, cử chỉ.",
            2: "Mức 2: Biểu đạt sự đồng cảm bằng hành động cụ thể (an ủi, vỗ tay, chia sẻ đồ chơi).",
            3: "Mức 3: Chủ động chia sẻ, an ủi bạn tự nhiên và thường xuyên không cần nhắc.",
            4: "Mức 4: Mời gọi, kết nối các bạn cùng chơi, sử dụng lời nói để hòa giải mâu thuẫn nhỏ."
        },
        "TC5": {
            1: "Mức 1: Còn phản ứng bản năng, bộc lộ sự khó chịu, lo lắng khi môi trường đổi.",
            2: "Mức 2: Hiểu liên hệ cảm xúc với ngoại cảnh và chủ động tìm sự chia sẻ từ cô.",
            3: "Mức 3: Biết lựa chọn không gian phù hợp (góc bình tĩnh) để giữ trạng thái ổn định.",
            4: "Mức 4: Chủ động nhắc nhở, giữ trật tự cùng cô để có không gian thoải mái."
        },
        "TC6": {
            1: "Mức 1: Chuyển hóa trạng thái bùng nổ sang lắng nghe khi được cô gọi đúng cảm xúc.",
            2: "Mức 2: Chủ động phối hợp kể lại sự việc, nguyên nhân khi có sự đồng cảm từ cô.",
            3: "Mức 3: Bình tĩnh, chủ động đề xuất giải quyết tình huống khi được công nhận.",
            4: "Mức 4: Hiểu nguyên nhân - kết quả của hành vi và đưa ra lời hứa không lặp lại."
        }
    },
    "Pre-primary (5-6 tuổi)": {
        "TC1": {
            1: "Mức 1: Chỉ nói được cảm xúc chung chung, chưa gọi tên được sắc thái thực tế.",
            2: "Mức 2: Sử dụng cụm từ cảm xúc bậc cao (hồi hộp, xấu hổ, tự hào).",
            3: "Mức 3: Lý giải được nguyên nhân, hiểu mối liên hệ giữa sự kiện và phản ứng.",
            4: "Mức 4: Nhận ra sớm, dự báo cường độ cảm xúc điềm tĩnh không cần nhắc nhở."
        },
        "TC2": {
            1: "Mức 1: Cảm xúc quá mạnh chỉ dùng âm thanh, hành động hoặc im lặng tuyệt đối.",
            2: "Mức 2: Diễn đạt được khi cô đặt câu hỏi lựa chọn với cảm xúc phức tạp.",
            3: "Mức 3: Nói rõ từ vựng sắc thái, tự kết nối logic nhân quả cảm xúc + nguyên nhân.",
            4: "Mức 4: Diễn đạt trọn vẹn cảm xúc bình tĩnh, rõ ràng kèm giải pháp khắc phục."
        },
        "TC3": {
            1: "Mức 1: Thời gian mất kiểm soát kéo dài (> 10 phút), từ chối vỗ về.",
            2: "Mức 2: Lấy lại cân bằng nhờ sự điều hướng của cô (5-7 phút).",
            3: "Mức 3: Tự điều chỉnh đạt 80%, hồi phục nhanh (3-5 phút), có ý thức quay lại nhóm.",
            4: "Mức 4: Tự phục hồi thời gian cực nhanh (< 2 phút), điều chỉnh thái độ phù hợp."
        },
        "TC4": {
            1: "Mức 1: Nhận biết cảm xúc bạn nhưng ưu tiên thỏa mãn nhu cầu cá nhân.",
            2: "Mức 2: Quan sát và thực hiện hành vi xã hội khi có sự nhắc nhở trực tiếp từ cô.",
            3: "Mức 3: Chủ động tương trợ tự phát, dùng kỹ năng thương lượng ('Tớ chơi trước, cậu chơi sau').",
            4: "Mức 4: Khả năng phối hợp nhóm xuất sắc, dẫn dắt hòa giải, tôn trọng sự khác biệt."
        },
        "TC5": {
            1: "Mức 1: Dễ bị kích động hoặc thu mình trước các thay đổi của môi trường.",
            2: "Mức 2: Nhận ra mình khó chịu do môi trường ('Ồn quá') nhưng chờ cô giải quyết.",
            3: "Mức 3: Biết tìm giải pháp thay thế, tự di chuyển ra chỗ yên tĩnh hơn.",
            4: "Mức 4: Giữ tâm thế ổn định, duy trì hiệu suất hoạt động bất chấp ngoại cảnh."
        },
        "TC6": {
            1: "Mức 1: Cần nhiều thời gian (> 15 phút), bị kẹt trong thế giới riêng.",
            2: "Mức 2: Chấp nhận sự đồng cảm nhưng thụ động, cần cô khích lệ thêm.",
            3: "Mức 3: Phản hồi tích cực ngay sau khi được công nhận, xác nhận 'Con đỡ buồn rồi'.",
            4: "Mức 4: Thể hiện sự trưởng thành: biết cảm ơn người lắng nghe, tìm cách giải quyết."
        }
    }
}

# -----------------------------------------------------------------------------
# 🤖 THUẬT TOÁN MA TRẬN TỰ ĐỘNG "NHẶT" MINH CHỨNG VÀO 6 TIÊU CHÍ EQ
# -----------------------------------------------------------------------------
def auto_map_daily_to_criteria(student_name, teacher_name, daily_df, eval_month=None, eval_school_year=None, teacher_key="", **kwargs):
    """ Tự động phân tích toàn bộ nhật ký trong tháng được chọn, trích xuất minh chứng đầy đủ cả tháng """
    if daily_df is None or daily_df.empty:
        return None
    
    t_col = "teacher" if "teacher" in daily_df.columns else "Teacher"
    s_col = "student" if "student" in daily_df.columns else "Student"
    date_col = "date" if "date" in daily_df.columns else "Date"
    emo_col = "emotions" if "emotions" in daily_df.columns else "Emotions"
    note_col = "note" if "note" in daily_df.columns else "Note"
    interv_col = "intervention" if "intervention" in daily_df.columns else "Intervention"
    
    def match_row_teacher(r):
        return is_teacher_match(r.get(t_col), teacher_key, teacher_name)
        
    def match_row_student(r):
        return is_student_match(r.get(s_col), student_name)
        
    def match_row_month(r):
        if not eval_month: return True
        d_val = clean_date_str(r.get(date_col))
        if not d_val or '/' not in d_val: return True
        parts = d_val.split('/')
        if len(parts) >= 2:
            try:
                row_m = int(parts[1])
                digits = re.findall(r'\d+', str(eval_month))
                if digits:
                    target_m = int(digits[0])
                    return row_m == target_m
            except Exception:
                pass
        return True

    def match_row_year(r):
        if not eval_school_year: return True
        d_val = clean_date_str(r.get(date_col))
        if not d_val or '/' not in d_val: return True
        parts = d_val.split('/')
        if len(parts) == 3:
            try:
                row_y = int(parts[2])
                y_digits = [int(y) for y in re.findall(r'\d{4}', str(eval_school_year))]
                if len(y_digits) == 2:
                    y_start, y_end = y_digits[0], y_digits[1]
                    row_m = int(parts[1])
                    if row_m >= 8 and row_y == y_start: return True
                    if row_m < 8 and row_y == y_end: return True
                    return False
            except Exception:
                pass
        return True

    std_mask = daily_df.apply(lambda r: match_row_teacher(r) and match_row_student(r) and match_row_month(r) and match_row_year(r), axis=1)
    std_logs = daily_df[std_mask].copy()
    
    if std_logs.empty:
        return None
        
    def parse_sort_key(d):
        d_clean = clean_date_str(d)
        parts = d_clean.split('/')
        if len(parts) == 3:
            try: return (int(parts[2]), int(parts[1]), int(parts[0]))
            except Exception: pass
        return (0, 0, 0)
        
    std_logs['_sort_dt'] = std_logs[date_col].apply(parse_sort_key)
    std_logs = std_logs.sort_values(by='_sort_dt').drop(columns=['_sort_dt'])
    
    neg_emotions_count = 0
    pos_emotions_count = 0
    total_logs = len(std_logs)
    
    context_evidences = []
    tc3_signals = []
    tc4_signals = []
    tc5_signals = []
    
    for _, row in std_logs.iterrows():
        emotions_text = str(row.get(emo_col, ''))
        note = str(row.get(note_col, '')).strip()
        interv = str(row.get(interv_col, '')).strip()
        dt_str = clean_date_str(row.get(date_col, ''))
        
        has_neg = any(neg_e in emotions_text for neg_e in ["Buồn", "Giận", "Lo lắng"])
        has_pos = any(pos_e in emotions_text for pos_e in ["Vui", "Hào hứng", "Yêu thương", "Tự hào"])
        
        if has_neg: neg_emotions_count += 1
        if has_pos: pos_emotions_count += 1
        
        if any(act in emotions_text for act in ["Đón trẻ", "Trả trẻ", "Tình huống phát sinh"]):
            if any(ne in emotions_text for ne in ["Giận", "Buồn", "Lo lắng"]):
                tc5_signals.append(1 if any(w in note.lower() for w in ["khóc", "ăn vạ"]) else 2)
            else:
                tc5_signals.append(4 if any(w in note.lower() for w in ["tự giác", "chủ động"]) else 3)
                
        if any(act in emotions_text for act in ["Hoạt động chiều", "Hoạt động có chủ đích", "Ăn trưa", "Ăn xế"]):
            if any(pe in emotions_text for pe in ["Yêu thương", "Tự hào"]) or any(w in note.lower() for w in ["an ủi", "chia sẻ", "giúp đỡ"]):
                tc4_signals.append(4 if any(w in note.lower() for w in ["chủ động", "hòa giải"]) else 3)
            elif "Giận" in emotions_text:
                tc4_signals.append(1 if any(w in note.lower() for w in ["đánh", "tranh đồ", "xô"]) else 2)
                
        if interv:
            if any(w in interv.lower() for w in ["tự dịu", "góc bình tĩnh", "tự giác", "ngay"]):
                tc3_signals.append(4)
            elif any(w in interv.lower() for w in ["ôm", "dỗ", "nhắc"]) and not any(w in interv.lower() for w in ["khóc lâu", "không nghe"]):
                tc3_signals.append(3 if any(w in interv.lower() for w in ["ngoan", "nghe lời"]) else 2)
            elif any(w in interv.lower() for w in ["khóc lâu", "không nghe", "can thiệp liên tục"]):
                tc3_signals.append(1)
                
        ev_item = f"• {dt_str}: {emotions_text}"
        if note and note.lower() not in ['nan', 'none']: ev_item += f" | Bối cảnh: {note}"
        if interv and interv.lower() not in ['nan', 'none']: ev_item += f" | Cô hỗ trợ: {interv}"
        context_evidences.append(ev_item)

    if tc3_signals:
        auto_tc3 = round(sum(tc3_signals) / len(tc3_signals))
    else:
        auto_tc3 = 1 if neg_emotions_count > total_logs * 0.4 else (2 if neg_emotions_count > 0 else 3)
        
    auto_tc1 = 1 if neg_emotions_count > total_logs * 0.5 else (2 if neg_emotions_count > 2 else (4 if pos_emotions_count > total_logs * 0.7 else 3))
    auto_tc2 = auto_tc1
    auto_tc4 = round(sum(tc4_signals) / len(tc4_signals)) if tc4_signals else 3
    auto_tc5 = round(sum(tc5_signals) / len(tc5_signals)) if tc5_signals else (2 if neg_emotions_count > 3 else 3)
    auto_tc6 = auto_tc3
    
    auto_tc1 = max(1, min(4, auto_tc1))
    auto_tc2 = max(1, min(4, auto_tc2))
    auto_tc3 = max(1, min(4, auto_tc3))
    auto_tc4 = max(1, min(4, auto_tc4))
    auto_tc5 = max(1, min(4, auto_tc5))
    auto_tc6 = max(1, min(4, auto_tc6))
    
    auto_peq = round((auto_tc1 + auto_tc2 + auto_tc3 + auto_tc4 + auto_tc5 + auto_tc6) / 6.0, 2)
    auto_group = "DUY TRÌ" if auto_peq >= 3.2 else ("CẦN CẢI THIỆN" if auto_peq >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")
    
    evidence_str = "\n".join(context_evidences) if context_evidences else "Bé sinh hoạt và học tập ổn định theo thời khóa biểu trong tháng."
    m_label = str(eval_month) if eval_month else "tháng"
    auto_context = f"Dựa trên {total_logs} ngày theo dõi hằng ngày trong tháng ({m_label}):\n{evidence_str}"
    
    if auto_group == "DUY TRÌ":
        auto_conclusion = f"Bé {student_name} có trí tuệ cảm xúc phát triển rất tích cực (PEQ={auto_peq}), thuộc nhóm DUY TRÌ PHONG ĐỘ. Bé tự chủ cảm xúc tốt và biết hòa nhập với bạn bè."
        auto_plan = f"Kế hoạch: Tiếp tục phát huy năng lực tự chủ, giao vai trò thủ lĩnh nhóm và khuyến khích bé hỗ trợ các bạn khác trong lớp."
    elif auto_group == "CẦN CẢI THIỆN":
        auto_conclusion = f"Bé {student_name} đang trong quá trình phát triển cảm xúc (PEQ={auto_peq}), thuộc nhóm CẦN CẢI THIỆN. Đã có nhận thức nhưng còn bộc phát ở một số tình huống."
        auto_plan = f"Kế hoạch: Hướng dẫn bé thực hành gọi tên cảm xúc, gợi ý sử dụng Góc bình tĩnh khi bé gặp khó khăn hoặc có xáo trộn."
    else:
        auto_conclusion = f"Bé {student_name} gặp nhiều khó khăn trong quản trị cảm xúc (PEQ={auto_peq}), thuộc nhóm HỖ TRỢ ĐẶC BIỆT. Bé dễ bùng nổ và cần sự đồng hành sát sao từ cô."
        auto_plan = f"Kế hoạch: Thiết lập can thiệp 1-1, sử dụng kỹ thuật dỗ dành ôm xoa dịu, phối hợp chặt chẽ với phụ huynh để thống nhất phương pháp tại nhà."
        
    return {
        "TC1": auto_tc1, "TC2": auto_tc2, "TC3": auto_tc3,
        "TC4": auto_tc4, "TC5": auto_tc5, "TC6": auto_tc6,
        "P_EQ": auto_peq, "Group_Clean": auto_group,
        "Context": auto_context, "Conclusion": auto_conclusion, "Plan": auto_plan
    }

# 3. DỮ LIỆU TÀI KHOẢN MẶC ĐỊNH & HÀM ĐỒNG BỘ GOOGLE SHEET
# -----------------------------------------------------------------------------
DEFAULT_USERS_DF = pd.DataFrame([
    {"username": "admin", "password": "admin123", "name": "Ban Giám Hiệu Tổng (Toàn Hệ Thống)", "role": "super_admin", "campus_code": "ALL", "campus": "Tất cả cơ sở", "class_name": "Tất cả", "status": "active"},
    {"username": "BGHHD", "password": "123456", "name": "BGH Cơ Sở Hà Đô", "role": "campus_admin", "campus_code": "HD", "campus": CAMPUS_MAP["HD"], "class_name": "Tất cả", "status": "active"},
    {"username": "BGHTTL", "password": "123456", "name": "BGH Cơ Sở Trần Thị Lý", "role": "campus_admin", "campus_code": "TTL", "campus": CAMPUS_MAP["TTL"], "class_name": "Tất cả", "status": "active"},
    {"username": "BGHDBM", "password": "123456", "name": "BGH Cơ Sở Dương Bạch Mai", "role": "campus_admin", "campus_code": "DBM", "campus": CAMPUS_MAP["DBM"], "class_name": "Tất cả", "status": "active"},
    {"username": "BGHHL", "password": "123456", "name": "BGH Cơ Sở Him Lam", "role": "campus_admin", "campus_code": "HL", "campus": CAMPUS_MAP["HL"], "class_name": "Tất cả", "status": "active"},
    {"username": "BGHLVS", "password": "123456", "name": "BGH Cơ Sở Lê Văn Sỹ", "role": "campus_admin", "campus_code": "LVS", "campus": CAMPUS_MAP["LVS"], "class_name": "Tất cả", "status": "active"}
])

def normalize_users_df(raw_rows, default_users_df):
    if not raw_rows:
        return default_users_df
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        std_row = {}
        std_row['username'] = get_row_value(r, ['username', 'user', 'tk', 'tendangnhap', 'taikhoan'])
        std_row['password'] = get_row_value(r, ['password', 'pass', 'matkhau'])
        std_row['name'] = get_row_value(r, ['name', 'hoten', 'tengiaovien', 'ten'])
        std_row['role'] = get_row_value(r, ['role', 'vaitro'])
        std_row['campus_code'] = get_row_value(r, ['campuscode', 'macoso', 'code'])
        std_row['campus'] = get_row_value(r, ['campus', 'coso'])
        std_row['class_name'] = get_row_value(r, ['classname', 'class', 'lop'])
        std_row['status'] = get_row_value(r, ['status', 'trangthai'], default='active')
        if std_row['username']:
            norm_rows.append(std_row)
            
    df = pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()
    for c in ['username', 'password', 'name', 'role', 'campus_code', 'campus', 'class_name', 'status']:
        if c not in df.columns: df[c] = ''
    all_df = pd.concat([default_users_df, df], ignore_index=True)
    all_df['_u_clean'] = all_df['username'].apply(clean_key)
    all_df = all_df[all_df['_u_clean'] != ''].drop_duplicates(subset=['_u_clean'], keep='last').drop(columns=['_u_clean'])
    return all_df

def normalize_students_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=['teacher_user', 'student_name', 'student_note'])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        std_row = {}
        std_row['teacher_user'] = clean_key(get_row_value(r, ['teacheruser', 'teacher', 'teacherusername', 'tuser', 'user', 'giaovien', 'tkgiaovien']))
        std_row['student_name'] = get_row_value(r, ['studentname', 'student', 'sname', 'tenhocsinh', 'hocsinh', 'tenbe', 'be'])
        std_row['student_note'] = get_row_value(r, ['studentnote', 'note', 'ghichu', 'luuy'])
        if std_row['student_name']:
            norm_rows.append(std_row)
    df = pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()
    for c in ['teacher_user', 'student_name', 'student_note']:
        if c not in df.columns: df[c] = ''
    return df

def normalize_evaluations_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=['teacher', 'campus', 'class', 'student', 'school_year', 'term', 'eval_date', 'tc1', 'tc2', 'tc3', 'tc4', 'tc5', 'tc6', 'p_eq', 'group_clean', 'context', 'conclusion', 'plan'])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        std_row = {}
        std_row['teacher'] = get_row_value(r, ['teacher', 'giaovien', 'tengiaovien'])
        std_row['campus'] = get_row_value(r, ['campus', 'coso'])
        std_row['class'] = get_row_value(r, ['class', 'lop', 'khoilop'])
        std_row['student'] = get_row_value(r, ['student', 'hocsinh', 'tenbe', 'tenhocsinh'])
        std_row['school_year'] = get_row_value(r, ['schoolyear', 'namhoc'])
        std_row['term'] = get_row_value(r, ['term', 'ky', 'kythang'])
        std_row['eval_date'] = get_row_value(r, ['evaldate', 'ngay', 'ngaydanhgia'])
        std_row['tc1'] = get_row_value(r, ['tc1'], default='0')
        std_row['tc2'] = get_row_value(r, ['tc2'], default='0')
        std_row['tc3'] = get_row_value(r, ['tc3'], default='0')
        std_row['tc4'] = get_row_value(r, ['tc4'], default='0')
        std_row['tc5'] = get_row_value(r, ['tc5'], default='0')
        std_row['tc6'] = get_row_value(r, ['tc6'], default='0')
        std_row['p_eq'] = get_row_value(r, ['peq', 'peqscore', 'diemtbpeq', 'diemtb'], default='0')
        std_row['group_clean'] = get_row_value(r, ['groupclean', 'nhom', 'nhomtrangthai'])
        std_row['context'] = get_row_value(r, ['context', 'boicanh', 'boicanhminhchungdienhinhhanhvicuthe'])
        std_row['conclusion'] = get_row_value(r, ['conclusion', 'ketluan', 'ketluanxuhuong'])
        std_row['plan'] = get_row_value(r, ['plan', 'kehoach', 'kehoachtacdongtieptheo'])
        norm_rows.append(std_row)
    return pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()

def normalize_dailylogs_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=['teacher', 'campus', 'class', 'student', 'date', 'routine', 'emotions', 'note', 'intervention', 'summary', 'details_json'])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        std_row = {
            'teacher': get_row_value(r, ['teacher', 'giaovien', 'tengiaovien']),
            'campus': get_row_value(r, ['campus', 'coso']),
            'class': get_row_value(r, ['class', 'lop', 'khoilop']),
            'student': get_row_value(r, ['student', 'hocsinh', 'tenbe', 'tenhocsinh']),
            'date': get_row_value(r, ['date', 'ngay']),
            'routine': get_row_value(r, ['routine', 'hoatdong']),
            'emotions': get_row_value(r, ['emotions', 'camxuc']),
            'note': get_row_value(r, ['note', 'ghichu', 'boicanh']),
            'intervention': get_row_value(r, ['intervention', 'canthiep', 'cohotro']),
            'summary': get_row_value(r, ['summary', 'nhanxet']),
            'details_json': get_row_value(r, ['detailsjson', 'details'])
        }
        norm_rows.append(std_row)
    return pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()

def normalize_comparisons_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=['teacher', 'campus', 'class', 'student', 'school_year', 'comp_type', 'period_1', 'period_2', 'score_term1', 'score_term2', 'delta', 'trend', 'conclusion', 'plan', 'comp_date'])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        std_row = {
            'teacher': get_row_value(r, ['teacher', 'giaovien', 'tengiaovien']),
            'campus': get_row_value(r, ['campus', 'coso']),
            'class': get_row_value(r, ['class', 'lop', 'khoilop']),
            'student': get_row_value(r, ['student', 'hocsinh', 'tenbe', 'tenhocsinh']),
            'school_year': get_row_value(r, ['schoolyear', 'namhoc']),
            'comp_type': get_row_value(r, ['comptype', 'loaisosanh']),
            'period_1': get_row_value(r, ['period1', 'dot1']),
            'period_2': get_row_value(r, ['period2', 'dot2']),
            'score_term1': get_row_value(r, ['scoreterm1', 'diemdot1'], default='0'),
            'score_term2': get_row_value(r, ['scoreterm2', 'diemdot2'], default='0'),
            'delta': get_row_value(r, ['delta', 'bienthien'], default='0'),
            'trend': get_row_value(r, ['trend', 'xuhuong', 'xuhuongeq']),
            'conclusion': get_row_value(r, ['conclusion', 'ketluan', 'ketluanxuhuong']),
            'plan': get_row_value(r, ['plan', 'kehoach', 'kehoachtacdongtieptheo']),
            'comp_date': get_row_value(r, ['compdate', 'ngay', 'ngaysosanh'])
        }
        norm_rows.append(std_row)
    return pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()

def load_all_from_gas():
    try:
        res = requests.get(f"{GAS_URL}?action=read_all", allow_redirects=True, timeout=15)
        if res.status_code == 200:
            data = res.json()
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}

def save_sheet_to_gas(sheet_name, df):
    try:
        clean_df = df.fillna("").astype(str)
        clean_df = clean_df.replace(["nan", "None", "NaN"], "")
        rows_list = clean_df.to_dict(orient="records")
        
        payload = {
            "action": "save_sheet",
            "sheet_name": sheet_name,
            "rows": rows_list
        }
        
        headers = {"Content-Type": "application/json"}
        res = requests.post(GAS_URL, data=json.dumps(payload), headers=headers, allow_redirects=True, timeout=20)
        
        if res.status_code == 200:
            try:
                res_data = res.json()
                if isinstance(res_data, dict) and res_data.get("status") == "error":
                    st.error(f"⚠️ Google Sheet báo lỗi: {res_data.get('message', 'Không thể ghi dữ liệu')}")
                    return False
            except Exception:
                pass
            return True
            
        fallback_res = requests.post(GAS_URL, data={"payload": json.dumps(payload)}, allow_redirects=True, timeout=20)
        if fallback_res.status_code == 200:
            return True
            
        st.error(f"⚠️ Google Sheet trả về mã lỗi HTTP: {res.status_code}")
        return False
        
    except Exception as e:
        st.error(f"⚠️ Lỗi kết nối Google Sheet: {e}")
        return False

def init_app_data(force_reload=False):
    if force_reload or 'gas_loaded' not in st.session_state:
        with st.spinner("🔄 Đang đồng bộ & nạp dữ liệu từ Google Trang tính..."):
            gas_data = load_all_from_gas()
            st.session_state.users_df = normalize_users_df(get_gas_sheet_rows(gas_data, "Users"), DEFAULT_USERS_DF)
            st.session_state.students_df = normalize_students_df(get_gas_sheet_rows(gas_data, "Students"))
            st.session_state.evaluations_df = normalize_evaluations_df(get_gas_sheet_rows(gas_data, "Evaluations"))
            st.session_state.daily_logs_df = normalize_dailylogs_df(get_gas_sheet_rows(gas_data, "DailyLogs"))
            st.session_state.comparisons_df = normalize_comparisons_df(get_gas_sheet_rows(gas_data, "Comparisons"))
            st.session_state.gas_loaded = True

init_app_data()

if 'logged_user' not in st.session_state:
    st.session_state.logged_user = None

if st.session_state.logged_user is None and hasattr(st, "query_params"):
    saved_user = st.query_params.get("user", None)
    if saved_user:
        st.session_state.logged_user = clean_key(saved_user)

def get_users_dict():
    u_dict = {}
    if "users_df" in st.session_state and not st.session_state.users_df.empty:
        for idx, row in st.session_state.users_df.iterrows():
            u_name = str(row.get("username", "")).strip()
            clean_u = clean_key(u_name)
            if clean_u and clean_u != "nan":
                u_dict[clean_u] = {
                    "raw_username": u_name,
                    "password": str(row.get("password", "")).strip(),
                    "name": str(row.get("name", u_name)).strip(),
                    "role": str(row.get("role", "teacher")).strip().lower(),
                    "campus_code": str(row.get("campus_code", "")).strip(),
                    "campus": str(row.get("campus", "")).strip(),
                    "class_name": str(row.get("class_name", "Chưa tạo lớp")).strip(),
                    "status": str(row.get("status", "active")).strip().lower()
                }
    return u_dict


def get_eval_record_for_period(student_name, teacher_name, period_label, school_year, user_key=""):
    e_df = st.session_state.evaluations_df
    if not e_df.empty:
        e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
        e_s_col = "student" if "student" in e_df.columns else "Student"
        e_term_col = "term" if "term" in e_df.columns else "Term"
        e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
        
        m_mask = e_df.apply(
            lambda r: is_teacher_match(r.get(e_t_col), user_key, teacher_name) and
                      is_student_match(r.get(e_s_col), student_name) and
                      is_term_match(r.get(e_term_col), period_label) and
                      is_year_match(r.get(e_y_col), school_year),
            axis=1
        )
        if m_mask.any():
            rec = e_df[m_mask].iloc[-1]
            p_val = pd.to_numeric(rec.get("p_eq", 0), errors='coerce') or 0.0
            return {
                "score": round(float(p_val), 2),
                "conclusion": str(rec.get("conclusion", "")),
                "plan": str(rec.get("plan", ""))
            }
            
    mapped = auto_map_daily_to_criteria(student_name, teacher_name, st.session_state.daily_logs_df, eval_month=period_label, eval_school_year=school_year, teacher_key=user_key)
    if mapped:
        return {
            "score": mapped["P_EQ"],
            "conclusion": mapped["Conclusion"],
            "plan": mapped["Plan"]
        }
        
    return {"score": 2.5, "conclusion": f"Bé {student_name} có tiến trình cảm xúc ổn định.", "plan": "Tiếp tục đồng hành hỗ trợ bé."}

def authenticate_user(login_u, login_p, users_dict):
    clean_u = clean_key(login_u)
    clean_p = str(login_p).strip()
    
    if not clean_u:
        return False, None, None, "EMPTY_USER"
        
    for u_key, u_info in users_dict.items():
        if clean_key(u_key) == clean_u:
            if u_info["password"] == clean_p:
                return True, u_key, u_info, "OK"
            else:
                return False, None, None, "WRONG_PASSWORD"
    return False, None, None, "NOT_FOUND"

# -----------------------------------------------------------------------------
# 4. HÀM CHUẨN HÓA BẢNG XUẤT FILE EXCEL/CSV
# -----------------------------------------------------------------------------
def format_evaluations_export(df):
    cols = [
        "STT", "Ngày đánh giá", "Tên học sinh", "Lớp", "Cơ sở", "Giáo viên",
        "Năm học", "Kỳ / Tháng",
        "TC1", "TC2", "TC3", "TC4", "TC5", "TC6",
        "Điểm TB (PEQ)", "Nhóm Trạng Thái",
        "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)",
        "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
    ]
    if df is None or df.empty:
        return pd.DataFrame(columns=cols)
    
    export_df = pd.DataFrame()
    export_df["STT"] = range(1, len(df) + 1)
    
    def get_series(c_name):
        if c_name in df.columns:
            return pd.Series(df[c_name].values, index=export_df.index)
        return pd.Series([""] * len(df), index=export_df.index)

    export_df["Ngày đánh giá"] = get_series("eval_date") if "eval_date" in df.columns else datetime.today().strftime("%d/%m/%Y")
    export_df["Tên học sinh"] = get_series("student")
    export_df["Lớp"] = get_series("class")
    export_df["Cơ sở"] = get_series("campus")
    export_df["Giáo viên"] = get_series("teacher")
    export_df["Năm học"] = get_series("school_year")
    export_df["Kỳ / Tháng"] = get_series("term")
    
    for tc in ["tc1", "tc2", "tc3", "tc4", "tc5", "tc6"]:
        export_df[tc.upper()] = pd.to_numeric(get_series(tc), errors='coerce').fillna(0)
        
    export_df["Điểm TB (PEQ)"] = pd.to_numeric(get_series("p_eq"), errors='coerce').fillna(0)
    export_df["Nhóm Trạng Thái"] = get_series("group_clean")
    export_df["Bối cảnh/Minh chứng điển hình (hành vi cụ thể)"] = get_series("context")
    export_df["Kết luận xu hướng"] = get_series("conclusion")
    export_df["Kế hoạch tác động tiếp theo"] = get_series("plan")
    
    return export_df

def format_comparisons_export(df):
    cols = [
        "STT", "Ngày so sánh", "Tên học sinh", "Lớp", "Cơ sở", "Giáo viên",
        "Năm học", "Loại so sánh", "Đợt 1", "Điểm đợt 1", "Đợt 2", "Điểm đợt 2",
        "Biến thiên", "Xu hướng EQ", "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
    ]
    if df is None or df.empty:
        return pd.DataFrame(columns=cols)
    
    export_df = pd.DataFrame()
    export_df["STT"] = range(1, len(df) + 1)
    
    def get_series(c_name):
        if c_name in df.columns:
            return pd.Series(df[c_name].values, index=export_df.index)
        return pd.Series([""] * len(df), index=export_df.index)

    export_df["Ngày so sánh"] = get_series("comp_date")
    export_df["Tên học sinh"] = get_series("student")
    export_df["Lớp"] = get_series("class")
    export_df["Cơ sở"] = get_series("campus")
    export_df["Giáo viên"] = get_series("teacher")
    export_df["Năm học"] = get_series("school_year")
    export_df["Loại so sánh"] = get_series("comp_type")
    export_df["Đợt 1"] = get_series("period_1")
    export_df["Điểm đợt 1"] = pd.to_numeric(get_series("score_term1"), errors='coerce').fillna(0.0)
    export_df["Đợt 2"] = get_series("period_2")
    export_df["Điểm đợt 2"] = pd.to_numeric(get_series("score_term2"), errors='coerce').fillna(0.0)
    export_df["Biến thiên"] = pd.to_numeric(get_series("delta"), errors='coerce').fillna(0.0)
    export_df["Xu hướng EQ"] = get_series("trend")
    export_df["Kết luận xu hướng"] = get_series("conclusion")
    export_df["Kế hoạch tác động tiếp theo"] = get_series("plan")
    
    return export_df


# -----------------------------------------------------------------------------
# 📑 HÀM XUẤT FILE BÁO CÁO CHUẨN MẪU THE FIRST ACADEMY (MÀU SẮC & CÔNG THỨC)
# -----------------------------------------------------------------------------
def export_exact_evaluations_csv(df_eval, class_name, teacher_name, campus_name, eval_month, school_year):
    title_line = f"BẢNG KẾT QUẢ TỔNG HỢP & PHÂN TÍCH XU HƯỚNG EQ CỦA TRẺ ({str(eval_month).upper()} - NĂM HỌC {school_year})"
    crit_ref_1 = "TC1: Nhận biết cảm xúc bản thân | TC2: Gọi tên và diễn đạt cảm xúc | TC3: Điều chỉnh và kiểm soát cảm xúc"
    crit_ref_2 = "TC4: Đồng cảm và quan hệ xã hội | TC5: Ảnh hưởng môi trường đến cảm xúc | TC6: Phản ứng khi cảm xúc được công nhận"
    scale_ref = "Thang đo: Mức 1 = 1 điểm | Mức 2 = 2 điểm | Mức 3 = 3 điểm | Mức 4 = 4 điểm"
    meta_line = f"Lớp: {class_name} | Tổng số học sinh: {len(df_eval)} | Giáo viên lớp: {teacher_name} | Cơ sở: {campus_name}"
    date_line = f"Ngày xuất báo cáo: {datetime.today().strftime('%d/%m/%Y')}"
    
    header_block = f"{title_line}\n{crit_ref_1}\n{crit_ref_2}\n{scale_ref}\n{meta_line}\n{date_line}\n"
    csv_body = df_eval.to_csv(index=False)
    
    formula_notes = """
Thông tin mô tả về công thức tính:
1. Công thức xác định Điểm EQ Tổng hợp (PEQ):
Với mỗi trẻ, ta tính điểm trung bình dựa trên 6 tiêu chí (mỗi tiêu chí từ Mức 1 đến Mức 4):
PEQ = (TC1 + TC2 + TC3 + TC4 + TC5 + TC6) / 6
2. Phân nhóm Trạng thái (Dựa trên điểm tháng hiện tại):
* Nhóm Duy trì (Phong độ ổn định): PEQ >= 3.2
- Đặc điểm: Trẻ có khả năng nhận diện, gọi tên và làm chủ cảm xúc tốt; biết hòa nhập và điều chỉnh hành vi tích cực.
- Hướng tác động: Khuyến khích trẻ phát huy, giao các vai trò thủ lĩnh nhóm.
* Nhóm Cần cải thiện (Đang phát triển): 2.0 <= PEQ < 3.2
- Đặc điểm: Đã có nhận thức về cảm xúc nhưng khả năng tự điều chỉnh chưa ổn định, còn bộc phát khi gặp tình huống xung đột.
- Hướng tác động: Hướng dẫn bé thực hành gọi tên cảm xúc, sử dụng Góc bình tĩnh khi gặp xáo trộn.
* Nhóm Hỗ trợ đặc biệt (Cần can thiệp): PEQ < 2.0
- Đặc điểm: Thường xuyên mất kiểm soát cảm xúc (khóc dai dẳng, ăn vạ, thu mình hoặc có hành vi xung đột mạnh).
- Hướng tác động: Cần cô theo dõi sát sao, thiết lập kế hoạch can thiệp 1-1 và phối hợp chặt chẽ với phụ huynh.
"""
    return (header_block + "\n" + csv_body + "\n" + formula_notes).encode('utf-8-sig')

def export_exact_comparisons_csv(df_comp, class_name, teacher_name, campus_name, school_year, period_1_label, period_2_label):
    title_line = f"BẢNG XU HƯỚNG PHÁT TRIỂN EQ CỦA TRẺ"
    subtitle_line = f"(Bảng này so sánh kết quả giữa 2 tháng (hoặc 2 kỳ) để đưa ra nhận định về sự tiến bộ)"
    meta_line = f"Lớp: {class_name} | Tổng số học sinh: {len(df_comp)} | Giáo viên lớp: {teacher_name} | Cơ sở: {campus_name} | Năm học: {school_year}"
    date_line = f"Ngày xuất báo cáo: {datetime.today().strftime('%d/%m/%Y')}"
    
    header_block = f"{title_line}\n{subtitle_line}\n{meta_line}\n{date_line}\n"
    csv_body = df_comp.to_csv(index=False)
    
    stats_df = calculate_class_stats(df_comp)
    stats_body = stats_df.to_csv(index=False)
    footer_block = f"""
Thông tin phân tích tổng hợp toàn lớp:
{stats_body}
"""
    return (header_block + "\n" + csv_body + "\n" + footer_block).encode('utf-8-sig')

def create_styled_evaluations_xlsx(df_eval, class_name, teacher_name, campus_name, eval_month, school_year):
    import io
    output = io.BytesIO()
    if not OPENPYXL_AVAILABLE:
        output.write(export_exact_evaluations_csv(df_eval, class_name, teacher_name, campus_name, eval_month, school_year))
        output.seek(0)
        return output.getvalue()
        
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Đánh Giá EQ 6 Tiêu Chí"
    
    tfa_yellow = "FFC107"
    header_fill = PatternFill(start_color=tfa_yellow, end_color=tfa_yellow, fill_type="solid")
    font_title = Font(name="Arial", size=14, bold=True, color="1A1A1A")
    font_bold = Font(name="Arial", size=10, bold=True)
    font_regular = Font(name="Arial", size=10)
    font_ref = Font(name="Arial", size=9, italic=True, color="444444")
    
    thin_border = Border(
        left=Side(style='thin', color='D0D0D0'),
        right=Side(style='thin', color='D0D0D0'),
        top=Side(style='thin', color='D0D0D0'),
        bottom=Side(style='thin', color='D0D0D0')
    )
    
    ws['A1'] = f"BẢNG KẾT QUẢ TỔNG HỢP & PHÂN TÍCH XU HƯỚNG EQ CỦA TRẺ ({str(eval_month).upper()} - NĂM HỌC {school_year})"
    ws['A1'].font = font_title
    
    ws['A2'] = "TC1: Nhận biết cảm xúc bản thân | TC2: Gọi tên và diễn đạt cảm xúc | TC3: Điều chỉnh và kiểm soát cảm xúc"
    ws['A2'].font = font_ref
    ws['A3'] = "TC4: Đồng cảm và quan hệ xã hội | TC5: Ảnh hưởng môi trường đến cảm xúc | TC6: Phản ứng khi cảm xúc được công nhận | Thang đo: Mức 1-4"
    ws['A3'].font = font_ref
    
    ws['A4'] = f"Lớp: {class_name} | Tổng số học sinh: {len(df_eval)} | Giáo viên lớp: {teacher_name} | Cơ sở: {campus_name} | Ngày xuất: {datetime.today().strftime('%d/%m/%Y')}"
    ws['A4'].font = font_bold
    
    headers = list(df_eval.columns)
    data_start_row = 6
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=data_start_row, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border
    ws.row_dimensions[data_start_row].height = 28
    
    green_fill = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")
    orange_fill = PatternFill(start_color="FFE0B2", end_color="FFE0B2", fill_type="solid")
    red_fill = PatternFill(start_color="FFCDD2", end_color="FFCDD2", fill_type="solid")
    
    green_font = Font(name="Arial", size=10, bold=True, color="1B5E20")
    orange_font = Font(name="Arial", size=10, bold=True, color="E65100")
    red_font = Font(name="Arial", size=10, bold=True, color="B71C1C")
    
    curr_row = data_start_row + 1
    for _, r_data in df_eval.iterrows():
        ws.row_dimensions[curr_row].height = 24
        for col_idx, h in enumerate(headers, 1):
            val = r_data[h]
            cell = ws.cell(row=curr_row, column=col_idx, value=val)
            cell.font = font_regular
            cell.border = thin_border
            cell.alignment = Alignment(vertical="center")
            
            if h in ["STT", "TC1", "TC2", "TC3", "TC4", "TC5", "TC6", "Điểm TB (PEQ)", "Nhóm Trạng Thái"]:
                cell.alignment = Alignment(horizontal="center", vertical="center")
                
            if h == "Tên học sinh":
                cell.font = font_bold
                
            if h == "Nhóm Trạng Thái":
                s_val = str(val).upper()
                if "DUY TRÌ" in s_val:
                    cell.fill = green_fill
                    cell.font = green_font
                elif "CẢI THIỆN" in s_val:
                    cell.fill = orange_fill
                    cell.font = orange_font
                elif "HỖ TRỢ" in s_val:
                    cell.fill = red_fill
                    cell.font = red_font
        curr_row += 1
        
    curr_row += 1
    ws.cell(row=curr_row, column=1, value="Thông tin mô tả về công thức tính:").font = font_bold
    curr_row += 1
    ws.cell(row=curr_row, column=1, value="1. Điểm TB (PEQ) = (TC1 + TC2 + TC3 + TC4 + TC5 + TC6) / 6 (Thang đo 4 Mức từ 1 đến 4 điểm)").font = font_regular
    curr_row += 1
    ws.cell(row=curr_row, column=1, value="2. Phân nhóm: Nhóm Duy trì (PEQ >= 3.2) | Nhóm Cần cải thiện (2.0 <= PEQ < 3.2) | Nhóm Hỗ trợ đặc biệt (PEQ < 2.0)").font = font_regular
    
    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = min(40, max(max_len + 3, 11))
        
    wb.save(output)
    output.seek(0)
    return output.getvalue()

def create_styled_comparisons_xlsx(df_comp, class_name, teacher_name, campus_name, school_year, period_1_label, period_2_label):
    import io
    output = io.BytesIO()
    if not OPENPYXL_AVAILABLE:
        output.write(export_exact_comparisons_csv(df_comp, class_name, teacher_name, campus_name, school_year, period_1_label, period_2_label))
        output.seek(0)
        return output.getvalue()
        
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Xu Hướng Phát Triển EQ"
    
    tfa_yellow = "FFC107"
    header_fill = PatternFill(start_color=tfa_yellow, end_color=tfa_yellow, fill_type="solid")
    font_title = Font(name="Arial", size=14, bold=True, color="1A1A1A")
    font_bold = Font(name="Arial", size=10, bold=True)
    font_regular = Font(name="Arial", size=10)
    font_subtitle = Font(name="Arial", size=9, italic=True, color="555555")
    
    thin_border = Border(
        left=Side(style='thin', color='D0D0D0'),
        right=Side(style='thin', color='D0D0D0'),
        top=Side(style='thin', color='D0D0D0'),
        bottom=Side(style='thin', color='D0D0D0')
    )
    
    ws['A1'] = "BẢNG XU HƯỚNG PHÁT TRIỂN EQ CỦA TRẺ"
    ws['A1'].font = font_title
    ws['A2'] = f"(Bảng này so sánh kết quả giữa 2 tháng (hoặc 2 kỳ) để đưa ra nhận định về sự tiến bộ)"
    ws['A2'].font = font_subtitle
    ws['A3'] = f"Lớp: {class_name} | Tổng số học sinh: {len(df_comp)} | Giáo viên: {teacher_name} | Cơ sở: {campus_name} | Năm học: {school_year}"
    ws['A3'].font = font_bold
    ws['A4'] = f"Ngày xuất báo cáo: {datetime.today().strftime('%d/%m/%Y')}"
    ws['A4'].font = font_subtitle
    
    headers = list(df_comp.columns)
    data_start_row = 6
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=data_start_row, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border
    ws.row_dimensions[data_start_row].height = 28
    
    green_fill = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")
    light_green = PatternFill(start_color="E8F5E9", end_color="E8F5E9", fill_type="solid")
    cyan_fill = PatternFill(start_color="E0F7FA", end_color="E0F7FA", fill_type="solid")
    red_fill = PatternFill(start_color="FFCDD2", end_color="FFCDD2", fill_type="solid")
    
    curr_row = data_start_row + 1
    for _, r_data in df_comp.iterrows():
        ws.row_dimensions[curr_row].height = 24
        for col_idx, h in enumerate(headers, 1):
            val = r_data[h]
            cell = ws.cell(row=curr_row, column=col_idx, value=val)
            cell.font = font_regular
            cell.border = thin_border
            cell.alignment = Alignment(vertical="center")
            
            if h in ["STT", headers[2], headers[3], "Biến thiên", "Xu hướng EQ"]:
                cell.alignment = Alignment(horizontal="center", vertical="center")
                
            if h == "Tên học sinh":
                cell.font = font_bold
                
            if h == "Xu hướng EQ":
                s_val = str(val).upper()
                if "VƯỢT BẬC" in s_val:
                    cell.fill = green_fill
                    cell.font = Font(name="Arial", size=10, bold=True, color="1B5E20")
                elif "TIẾN BỘ" in s_val:
                    cell.fill = light_green
                    cell.font = Font(name="Arial", size=10, bold=True, color="2E7D32")
                elif "DUY TRÌ" in s_val:
                    cell.fill = cyan_fill
                    cell.font = Font(name="Arial", size=10, bold=True, color="006064")
                elif "CẦN LƯU Ý" in s_val or "THỤT LÙI" in s_val:
                    cell.fill = red_fill
                    cell.font = Font(name="Arial", size=10, bold=True, color="B71C1C")
        curr_row += 1
        
    curr_row += 2
    ws.cell(row=curr_row, column=1, value="Thông tin phân tích tổng hợp toàn lớp:").font = font_bold
    curr_row += 1
    
    stats_df = calculate_class_stats(df_comp)
    for col_idx, sh in enumerate(stats_df.columns, 1):
        scell = ws.cell(row=curr_row, column=col_idx, value=sh)
        scell.fill = PatternFill(start_color="FFF3C4", end_color="FFF3C4", fill_type="solid")
        scell.font = font_bold
        scell.border = thin_border
    curr_row += 1
    for _, srow in stats_df.iterrows():
        for col_idx, sh in enumerate(stats_df.columns, 1):
            scell = ws.cell(row=curr_row, column=col_idx, value=srow[sh])
            scell.font = font_regular
            scell.border = thin_border
            if col_idx > 1:
                scell.alignment = Alignment(horizontal="center")
        curr_row += 1
        
    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = min(40, max(max_len + 3, 12))
        
    wb.save(output)
    output.seek(0)
    return output.getvalue()

def calculate_class_stats(df_comp):
    if df_comp is None or df_comp.empty:
        return pd.DataFrame([
            {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm DUY TRÌ (PEQ >= 3.2)", "Đợt 1": "0.00%", "Đợt 2": "0.00%", "Thay đổi (%)": "+0.00%"},
            {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm CẦN CẢI THIỆN (2.0 <= PEQ < 3.2)", "Đợt 1": "0.00%", "Đợt 2": "0.00%", "Thay đổi (%)": "+0.00%"},
            {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm HỖ TRỢ ĐẶC BIỆT (PEQ < 2.0)", "Đợt 1": "0.00%", "Đợt 2": "0.00%", "Thay đổi (%)": "+0.00%"}
        ])
    
    total_stds = len(df_comp)
    col_s1 = "score_term1" if "score_term1" in df_comp.columns else "Score_Term1"
    col_s2 = "score_term2" if "score_term2" in df_comp.columns else "Score_Term2"
    
    s1 = pd.to_numeric(df_comp[col_s1], errors='coerce').fillna(0) if col_s1 in df_comp.columns else pd.Series([0.0] * total_stds)
    s2 = pd.to_numeric(df_comp[col_s2], errors='coerce').fillna(0) if col_s2 in df_comp.columns else pd.Series([0.0] * total_stds)
    
    duy_tri_1 = (s1 >= 3.2).sum() / total_stds * 100
    duy_tri_2 = (s2 >= 3.2).sum() / total_stds * 100
    
    cai_thien_1 = ((s1 >= 2.0) & (s1 < 3.2)).sum() / total_stds * 100
    cai_thien_2 = ((s2 >= 2.0) & (s2 < 3.2)).sum() / total_stds * 100
    
    ho_tro_1 = (s1 < 2.0).sum() / total_stds * 100
    ho_tro_2 = (s2 < 2.0).sum() / total_stds * 100
    
    return pd.DataFrame([
        {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm DUY TRÌ (PEQ >= 3.2)", "Đợt 1": f"{duy_tri_1:.2f}%", "Đợt 2": f"{duy_tri_2:.2f}%", "Thay đổi (%)": f"{duy_tri_2 - duy_tri_1:+.2f}%"},
        {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm CẦN CẢI THIỆN (2.0 <= PEQ < 3.2)", "Đợt 1": f"{cai_thien_1:.2f}%", "Đợt 2": f"{cai_thien_2:.2f}%", "Thay đổi (%)": f"{cai_thien_2 - cai_thien_1:+.2f}%"},
        {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm HỖ TRỢ ĐẶC BIỆT (PEQ < 2.0)", "Đợt 1": f"{ho_tro_1:.2f}%", "Đợt 2": f"{ho_tro_2:.2f}%", "Thay đổi (%)": f"{ho_tro_2 - ho_tro_1:+.2f}%"}
    ])

# -----------------------------------------------------------------------------
# 5. HÀM HỖ TRỢ VẼ BIỂU ĐỒ
# -----------------------------------------------------------------------------
def render_eq_charts(eval_df, title_prefix=""):
    if eval_df is None or eval_df.empty:
        st.info("Chưa có đủ dữ liệu để vẽ biểu đồ trực quan.")
        return
    
    st.markdown(f"#### 📊 BIỂU ĐỒ TRỰC QUAN PHÂN TÍCH CẢM XÚC EQ {title_prefix.upper()}")
    col_chart1, col_chart2 = st.columns(2)
    
    grp_col = "group_clean" if "group_clean" in eval_df.columns else "Group_Clean"
    counts = eval_df[grp_col].value_counts().reset_index() if grp_col in eval_df.columns else pd.DataFrame()
    if not counts.empty:
        counts.columns = ["Nhóm EQ", "Số lượng"]
        color_map = { "DUY TRÌ": "#4CAF50", "CẦN CẢI THIỆN": "#FF9800", "HỖ TRỢ ĐẶC BIỆT": "#EF5350" }
        
        with col_chart1:
            fig_pie = px.pie(
                counts, names="Nhóm EQ", values="Số lượng", 
                title="<b>Tỉ lệ Phân bố các Nhóm Trạng Thái EQ</b>",
                color="Nhóm EQ", color_discrete_map=color_map, hole=0.45
            )
            fig_pie.update_traces(textinfo='percent+label', textfont_size=13)
            fig_pie.update_layout(showlegend=True, margin=dict(t=40, b=20, l=20, r=20))
            st.plotly_chart(fig_pie, use_container_width=True)
        
    tc_keys = ["tc1", "tc2", "tc3", "tc4", "tc5", "tc6"]
    tc_names = ["TC1: Nhận biết", "TC2: Bày tỏ", "TC3: Kiềm chế", "TC4: Đồng cảm", "TC5: Thích ứng", "TC6: Lắng nghe"]
    avg_scores = []
    for k in tc_keys:
        col_name = k if k in eval_df.columns else k.upper()
        if col_name in eval_df.columns:
            avg_scores.append(round(pd.to_numeric(eval_df[col_name], errors='coerce').mean(), 2))
        else:
            avg_scores.append(0)
    
    if len(avg_scores) == 6:
        df_tc = pd.DataFrame({"Tiêu chí": tc_names, "Điểm TB": avg_scores})
        with col_chart2:
            fig_bar = px.bar(
                df_tc, x="Tiêu chí", y="Điểm TB", text="Điểm TB",
                title="<b>Điểm Trung Bình 6 Tiêu Chí EQ (Thang 1-4)</b>",
                color="Điểm TB", color_continuous_scale=["#FFE082", "#FFC107", "#FF8F00"]
            )
            fig_bar.update_traces(textposition='outside')
            fig_bar.update_layout(yaxis_range=[0, 4.5], margin=dict(t=40, b=20, l=20, r=20))
            st.plotly_chart(fig_bar, use_container_width=True)

# -----------------------------------------------------------------------------
# 6. HEADER THƯƠNG HIỆU CHÍNH
# -----------------------------------------------------------------------------
head_col1, head_col2 = st.columns([1.2, 3.8])
with head_col1:
    if os.path.exists(LOGO_FILE): st.image(LOGO_FILE, width=220)
    else: st.write("☀️ **THE FIRST ACADEMY**")
with head_col2:
    st.markdown("""
        <div class="main-header">
            <h2>THE FIRST ACADEMY (TFA) - EMOTIONAL INTELLIGENCE SYSTEM</h2>
            <p>Hệ thống Đánh giá & Theo dõi Xu hướng Phát triển Cảm xúc (EQ) Mầm Non Chuẩn Hóa</p>
        </div>
    """, unsafe_allow_html=True)

# -----------------------------------------------------------------------------
# 7. GIAO DIỆN BÌA NGOÀI & ĐĂNG NHẬP
# -----------------------------------------------------------------------------
users_dict = get_users_dict()

if st.session_state.logged_user is None:
    col_left, col_right = st.columns([1.1, 1.9], gap="large")
    
    with col_left:
        st.markdown("""
            <div class="login-card">
                <h3 style="color: #1A1A1A; margin-top: 5px; font-weight: 700;">🔐 ĐĂNG NHẬP HỆ THỐNG</h3>
                <p style="color: #666; font-size: 13px; margin-bottom: 15px;">Dành cho Ban Giám Hiệu & Giáo Viên TFA</p>
            </div>
        """, unsafe_allow_html=True)
        
        if os.path.exists(LOGO_FILE): st.image(LOGO_FILE, width=260)
        
        with st.form(key="login_form"):
            login_user = st.text_input("👤 Tên đăng nhập:", placeholder="Nhập tên đăng nhập...").strip()
            login_pass = st.text_input("🔑 Mật khẩu:", type="password", placeholder="Nhập mật khẩu...").strip()
            st.write("")
            btn_login = st.form_submit_button("🚀 CỔNG ĐĂNG NHẬP (Nhấn Enter)")
            
            if btn_login:
                success, u_key, u_info, err_code = authenticate_user(login_user, login_pass, users_dict)
                if success:
                    if u_info.get("status", "active") == "inactive":
                        st.error("❌ Tài khoản này đã bị NGƯNG HIỆU LỰC hoạt động!")
                    else:
                        st.session_state.logged_user = u_key
                        if hasattr(st, "query_params"):
                            st.query_params["user"] = u_key
                        st.success(f"🎉 Đăng nhập thành công! Chào mừng {u_info['name']}")
                        st.rerun()
                elif err_code == "WRONG_PASSWORD":
                    st.error("❌ Mật khẩu không chính xác!")
                else:
                    st.error(f"❌ Tên đăng nhập `{login_user}` không tồn tại trên hệ thống!")

        st.markdown("---")
        if st.button("🔄 Nạp Tải Lại Dữ Liệu Từ Google Sheet"):
            init_app_data(force_reload=True)
            st.success("🎉 Đã tải lại dữ liệu mới nhất từ Google Trang tính!")
            st.rerun()

    with col_right:
        st.markdown("""
            <div class="info-card">
                <h3 style="color: #000; margin-top:0;">🏫 HỆ THỐNG TRƯỜNG MẦM NON SONG NGỮ THE FIRST ACADEMY</h3>
                <p style="color: #444; line-height: 1.6; font-size: 14.5px;">
                    <b>The FIRST Academy (TFA)</b> là môi trường giáo dục mầm non song ngữ hiện đại, nơi mỗi đứa trẻ được chăm sóc và phát triển toàn diện cả về <b>Trí tuệ (IQ)</b> lẫn <b>Cảm xúc (EQ)</b>.
                </p>
            </div>
        """, unsafe_allow_html=True)
        
        st.markdown("#### 📍 Mạng lưới 5 Cơ sở Toàn hệ thống")
        st.markdown("""
            <div>
                <span class="campus-badge">🏢 TFA Hà Đô (Phường Cát Lái, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Lê Văn Sỹ (Phường Phú Nhuận, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Dương Bạch Mai (Quận 8, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Him Lam (Phường Tân Hưng, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Trần Thị Lý (Đà Nẵng)</span>
            </div>
        """, unsafe_allow_html=True)

# -----------------------------------------------------------------------------
# 8. KHÔNG GIAN LÀM VIỆC TRONG APP (SAU KHI ĐĂNG NHẬP)
# -----------------------------------------------------------------------------
else:
    user_info = users_dict.get(st.session_state.logged_user, {
        "name": "Người dùng", "role": "teacher", "campus": "TFA", "class_name": "Lớp"
    })
    user_key = st.session_state.logged_user
    role = user_info.get("role", "teacher")
    
    if os.path.exists(LOGO_FILE): st.sidebar.image(LOGO_FILE, width=220)
    st.sidebar.markdown(f"### 👤 Người dùng: **{user_info['name']}**")
    
    if role == "super_admin":
        st.sidebar.error("👑 **Vai trò:** Admin Tổng (Toàn Hệ Thống)")
    elif role == "campus_admin":
        st.sidebar.warning(f"🏫 **Vai trò:** BGH - {user_info['campus']}")
    else:
        st.sidebar.info(f"🏢 **Cơ sở:** {user_info['campus']}\n\n👩‍🏫 **Lớp:** {user_info.get('class_name', 'Chưa tạo lớp')}")
    
    if st.sidebar.button("🚪 Đăng Xuất"):
        st.session_state.logged_user = None
        if hasattr(st, "query_params") and "user" in st.query_params:
            del st.query_params["user"]
        st.rerun()

    st.sidebar.markdown("---")

    # =========================================================================
    # VAI TRÒ 1: ADMIN TỔNG (SUPER ADMIN)
    # =========================================================================
    if role == "super_admin":
        main_menu = st.sidebar.radio("DANH MỤC SUPER ADMIN:", [
            "👑 1. Tạo & Quản lý Tài khoản BGH",
            "📊 2. Báo cáo EQ Toàn Hệ Thống",
            "📈 3. Bảng So Sánh & Xu Hướng EQ",
            "📝 4. Nhật ký Cảm xúc Toàn Trường"
        ])
        
        if main_menu == "👑 1. Tạo & Quản lý Tài khoản BGH":
            st.subheader("👑 TẠO & QUẢN LÝ TÀI KHOẢN BGH CƠ SỞ")
            with st.form(key="form_create_bgh", clear_on_submit=True):
                col1, col2 = st.columns(2)
                with col1: BGH_code = st.selectbox("Chọn Cơ sở quản lý:", list(CAMPUS_MAP.keys()), format_func=lambda x: f"{x} - {CAMPUS_MAP[x]}")
                with col2: BGH_name = st.text_input("Tên đại diện BGH:", value=f"BGH {CAMPUS_MAP[BGH_code]}").strip()
                BGH_u = st.text_input("Tên đăng nhập BGH:", value=f"BGH{BGH_code}").strip()
                BGH_p = st.text_input("Mật khẩu BGH:", value="123456")
                btn_bgh = st.form_submit_button("➕ Tạo Tài Khoản BGH (Nhấn Enter)")
                
                if btn_bgh:
                    clean_bgh_u = clean_key(BGH_u)
                    if clean_bgh_u in users_dict:
                        st.warning(f"⚠️ Tên đăng nhập `{BGH_u}` đã tồn tại!")
                    else:
                        new_row = pd.DataFrame([{
                            "username": BGH_u, "password": BGH_p, "name": BGH_name,
                            "role": "campus_admin", "campus_code": BGH_code,
                            "campus": CAMPUS_MAP[BGH_code], "class_name": "Tất cả", "status": "active"
                        }])
                        st.session_state.users_df = pd.concat([st.session_state.users_df, new_row], ignore_index=True)
                        st.session_state.users_df["_clean"] = st.session_state.users_df["username"].apply(clean_key)
                        st.session_state.users_df = st.session_state.users_df.drop_duplicates(subset=["_clean"], keep="last").drop(columns=["_clean"])
                        
                        if save_sheet_to_gas("Users", st.session_state.users_df):
                            st.success(f"🎉 Đã lưu vĩnh viễn trên Google Sheets! TK: `{BGH_u}` | Mật khẩu: `{BGH_p}`")
                            st.rerun()

            st.markdown("---")
            st.dataframe(st.session_state.users_df, use_container_width=True)

        elif main_menu == "📊 2. Báo cáo EQ Toàn Hệ Thống":
            st.subheader("📊 BÁO CÁO TỔNG HỢP EQ TOÀN HỆ THỐNG")
            df_eval_raw = st.session_state.evaluations_df
            df_daily_raw = st.session_state.daily_logs_df
            
            st.markdown("##### 🔍 Bộ Lọc Dữ Liệu Báo Cáo Chuyên Sâu (Toàn Trường - 6 Cấp Liên Thông)")
            col_f1, col_f2, col_f3 = st.columns(3)
            with col_f1:
                sa_sel_campus = st.selectbox("1. Chọn Cơ sở:", ["Tất cả cơ sở"] + list(CAMPUS_MAP.values()), key="sa_eval_campus")
                sa_sel_campus_code = [k for k, v in CAMPUS_MAP.items() if v == sa_sel_campus][0] if sa_sel_campus in CAMPUS_MAP.values() else "ALL"
            with col_f2:
                sa_sel_class = st.selectbox("2. Chọn Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="sa_eval_class")
            with col_f3:
                sa_sel_year = st.selectbox("3. Chọn Năm Học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="sa_eval_year")
                
            col_f4, col_f5, col_f6 = st.columns(3)
            with col_f4:
                sa_sel_term = st.selectbox("4. Chọn Kỳ / Tháng:", ["Tất cả kỳ/tháng", "Tháng 9", "Tháng 10", "Tháng 11", "Tháng 12", "Tháng 1", "Tháng 2", "Tháng 3", "Tháng 4", "Tháng 5", "Kỳ 1", "Kỳ 2"], key="sa_eval_term")
            
            u_df = st.session_state.users_df
            avail_teachers = ["Tất cả giáo viên"]
            if not u_df.empty:
                f_u = u_df[u_df["role"] == "teacher"]
                if sa_sel_campus_code != "ALL":
                    f_u = f_u[f_u["campus_code"].astype(str).str.strip().str.upper() == sa_sel_campus_code.upper()]
                if sa_sel_class != "Tất cả các lớp":
                    f_u = f_u[f_u["class_name"].apply(lambda v: is_class_match(v, sa_sel_class))]
                for _, u_r in f_u.iterrows():
                    t_n = str(u_r.get("name", u_r.get("username", ""))).strip()
                    if t_n and t_n not in avail_teachers: avail_teachers.append(t_n)
                    
            with col_f5:
                sa_sel_teacher = st.selectbox("5. Chọn Giáo Viên:", avail_teachers, key="sa_eval_teacher")
                
            s_df = st.session_state.students_df
            avail_students = ["Tất cả học sinh"]
            if not s_df.empty:
                if sa_sel_teacher != "Tất cả giáo viên":
                    s_df = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, sa_sel_teacher, sa_sel_teacher))]
                for _, s_r in s_df.iterrows():
                    st_n = str(s_r.get("student_name", "")).strip()
                    if st_n and st_n not in avail_students: avail_students.append(st_n)
            with col_f6:
                sa_sel_student = st.selectbox("6. Chọn Học Sinh:", avail_students, key="sa_eval_student")

            st.markdown("---")
            
            df_filtered_eval = filter_records_multilevel(
                df_eval_raw, campus_code=sa_sel_campus_code, campus_name=sa_sel_campus,
                class_type=sa_sel_class, school_year=sa_sel_year, term_val=sa_sel_term,
                teacher_name=sa_sel_teacher, student_name=sa_sel_student
            )
            df_export = format_evaluations_export(df_filtered_eval)
            
            st.markdown("#### 📊 1. Báo Cáo Đánh Giá EQ 6 Tiêu Chí (Đã Lưu)")
            st.dataframe(df_export, use_container_width=True)
            if not df_filtered_eval.empty:
                render_eq_charts(df_filtered_eval, "(Toàn Trường - Theo Bộ Lọc)")
                st.download_button(
                    "📥 Tải File Báo Cáo EQ 6 Tiêu Chí (.csv)",
                    df_export.to_csv(index=False).encode('utf-8-sig'),
                    f"Bao_Cao_EQ_6_Tieu_Chi_TFA_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv"
                )
            else:
                st.info("ℹ️ Chưa ghi nhận đánh giá EQ 6 Tiêu chí chính thức phù hợp với bộ lọc này.")

            st.markdown("---")
            
            st.markdown("#### ⚡ 2. TỰ ĐỘNG TỔNG HỢP & XUẤT BÁO CÁO EQ TỪ NHẬT KÝ HẰNG NGÀY (DAILY LOGS)")
            st.caption("💡 Tính năng dành riêng cho BGH & Admin: Tự động gom Nhật ký ngày của trẻ do các cô nhập, ma trận hóa điểm 6 Tiêu chí & trích xuất minh chứng bối cảnh mà KHÔNG CẦN chờ Giáo viên phải bấm đánh giá.")
            
            df_filtered_daily = filter_records_multilevel(
                df_daily_raw, campus_code=sa_sel_campus_code, campus_name=sa_sel_campus,
                class_type=sa_sel_class, school_year=sa_sel_year, term_val=sa_sel_term,
                teacher_name=sa_sel_teacher, student_name=sa_sel_student
            )
            
            if not df_filtered_daily.empty:
                auto_rows = []
                s_col = "student" if "student" in df_filtered_daily.columns else "Student"
                t_col = "teacher" if "teacher" in df_filtered_daily.columns else "Teacher"
                c_col = "campus" if "campus" in df_filtered_daily.columns else "Campus"
                cls_col = "class" if "class" in df_filtered_daily.columns else "Class"
                
                unique_pairs = df_filtered_daily[[s_col, t_col]].drop_duplicates()
                stt = 1
                for _, p_row in unique_pairs.iterrows():
                    st_name = str(p_row[s_col]).strip()
                    tc_name = str(p_row[t_col]).strip()
                    
                    mapped = auto_map_daily_to_criteria(st_name, tc_name, df_filtered_daily)
                    if mapped:
                        pair_logs = df_filtered_daily[
                            (df_filtered_daily[s_col].apply(clean_key) == clean_key(st_name)) & 
                            (df_filtered_daily[t_col].apply(clean_key) == clean_key(tc_name))
                        ]
                        cp_val = pair_logs.iloc[0].get(c_col, sa_sel_campus)
                        cl_val = pair_logs.iloc[0].get(cls_col, sa_sel_class)
                        
                        auto_rows.append({
                            "STT": stt,
                            "Tên học sinh": st_name,
                            "Giáo viên": tc_name,
                            "Cơ sở": cp_val,
                            "Lớp": cl_val,
                            "Năm học": sa_sel_year if sa_sel_year != "Tất cả năm học" else "2025 - 2026",
                            "Kỳ / Tháng": sa_sel_term if sa_sel_term != "Tất cả kỳ/tháng" else "Tháng hiện tại",
                            "Số ngày theo dõi": len(pair_logs),
                            "TC1": mapped["TC1"], "TC2": mapped["TC2"], "TC3": mapped["TC3"],
                            "TC4": mapped["TC4"], "TC5": mapped["TC5"], "TC6": mapped["TC6"],
                            "Điểm TB (PEQ)": mapped["P_EQ"],
                            "Nhóm Trạng Thái": mapped["Group_Clean"],
                            "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)": mapped["Context"],
                            "Kết luận xu hướng": mapped["Conclusion"],
                            "Kế hoạch tác động tiếp theo": mapped["Plan"]
                        })
                        stt += 1
                        
                if auto_rows:
                    df_auto_export = pd.DataFrame(auto_rows)
                    st.dataframe(df_auto_export, use_container_width=True)
                    st.download_button(
                        "📥 Tải Báo Cáo EQ Tự Động Từ Nhật Ký Ngày (.csv)",
                        df_auto_export.to_csv(index=False).encode('utf-8-sig'),
                        f"Bao_Cao_EQ_Tu_Dong_Nhat_Ky_Day_TFA_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv"
                    )
                else:
                    st.info("ℹ️ Chưa đủ dữ liệu Nhật ký hằng ngày để tự động tổng hợp báo cáo.")
            else:
                st.info("ℹ️ Không có dữ liệu Nhật ký cảm xúc hằng ngày phù hợp với bộ lọc hiện tại.")

        elif main_menu == "📈 3. Bảng So Sánh & Xu Hướng EQ":
            st.subheader("📈 BẢNG SO SÁNH & XU HƯỚNG PHÁT TRIỂN EQ TOÀN TRƯỜNG")
            df_comp_raw = st.session_state.comparisons_df
            df_comp_export = format_comparisons_export(df_comp_raw)
            
            st.dataframe(df_comp_export, use_container_width=True)
            st.markdown("##### 📊 Bảng Thống Kê Chỉ Số Biến Thiên Toàn Trường")
            st.table(calculate_class_stats(df_comp_raw))
            
            st.download_button(
                "📥 Xuất File CSV/Excel Bảng Xu Hướng EQ Chuẩn Mẫu",
                df_comp_export.to_csv(index=False).encode('utf-8-sig'),
                f"Bang_Xu_Huong_EQ_TFA_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv"
            )

        else:
            st.subheader("📝 NHẬT KÝ CẢM XÚC TOÀN HỆ THỐNG")
            st.dataframe(st.session_state.daily_logs_df, use_container_width=True)

    # =========================================================================
    # VAI TRÒ 2: BGH TỪNG CƠ SỞ (CAMPUS ADMIN)
    # =========================================================================
    elif role == "campus_admin":
        my_campus = user_info['campus']
        my_code = user_info['campus_code']
        main_menu = st.sidebar.radio(f"DANH MỤC BGH ({my_code}):", [
            f"🏫 1. Tạo & Quản lý Giáo viên ({my_code})",
            f"📊 2. Báo cáo EQ Cơ sở ({my_code})",
            f"📈 3. Bảng So Sánh Xu Hướng ({my_code})"
        ])
        
        if main_menu == f"🏫 1. Tạo & Quản lý Giáo viên ({my_code})":
            st.subheader(f"🏫 BGH QUẢN LÝ VÀ TẠO TÀI KHOẢN GIÁO VIÊN: {my_campus.upper()}")
            
            with st.form(key="form_create_gv", clear_on_submit=True):
                st.markdown("##### ➕ Tạo Tài Khoản Giáo Viên Mới (Gõ xong nhấn Enter)")
                col1, col2, col3 = st.columns([1.5, 2, 1.5])
                with col1: t_class = st.selectbox("Khối Lớp phụ trách:", TFA_CLASSES)
                with col2: t_name = st.text_input("Họ và tên Giáo viên:").strip()
                with col3: t_phone = st.text_input("Số điện thoại (dùng làm SĐT/TK):").strip()
                
                btn_gv = st.form_submit_button("➕ Tạo Tài Khoản Giáo Viên (Hoặc nhấn Enter)")
                
                if btn_gv:
                    if t_phone and t_name:
                        gen_u = f"{t_phone}{my_code}"
                        clean_gen_u = clean_key(gen_u)
                        if clean_gen_u in users_dict:
                            st.warning(f"⚠️ Tài khoản `{gen_u}` đã tồn tại!")
                        else:
                            new_row = pd.DataFrame([{
                                "username": gen_u, "password": "123456", "name": t_name,
                                "role": "teacher", "campus_code": my_code,
                                "campus": my_campus, "class_name": t_class, "status": "active"
                            }])
                            st.session_state.users_df = pd.concat([st.session_state.users_df, new_row], ignore_index=True)
                            st.session_state.users_df["_clean"] = st.session_state.users_df["username"].apply(clean_key)
                            st.session_state.users_df = st.session_state.users_df.drop_duplicates(subset=["_clean"], keep="last").drop(columns=["_clean"])
                            
                            if save_sheet_to_gas("Users", st.session_state.users_df):
                                st.success(f"🎉 Đã lưu vĩnh viễn giáo viên {t_name} trên Google Sheets! TK: `{gen_u}` | Mật khẩu: `123456`")
                                st.rerun()
                    else:
                        st.warning("⚠️ Vui lòng nhập đầy đủ Họ tên và Số điện thoại!")

            st.markdown("---")
            st.markdown(f"##### 📋 Danh Sách Giáo Viên Cơ Sở {my_code}")
            
            col_campus = "campus_code" if "campus_code" in st.session_state.users_df.columns else "Campus_Code"
            col_role = "role" if "role" in st.session_state.users_df.columns else "Role"
            
            gv_df = st.session_state.users_df[
                (st.session_state.users_df[col_role].apply(clean_key) == 'teacher') & 
                (st.session_state.users_df[col_campus].apply(clean_key) == clean_key(my_code))
            ]
            gv_idx_list = gv_df.index.tolist()
            
            if gv_idx_list:
                for idx in gv_idx_list:
                    row = st.session_state.users_df.loc[idx]
                    u_username = row.get('username', row.get('Username', ''))
                    u_name = row.get('name', row.get('Name', ''))
                    u_class = row.get('class_name', row.get('Class_Name', 'Chưa xếp lớp'))
                    u_status = row.get('status', row.get('Status', 'active'))
                    status_badge = "🟢 Đang hoạt động" if clean_key(u_status) == "active" else "🔴 Đã khóa"
                    
                    c_g1, c_g2, c_g3, c_g4 = st.columns([2.5, 1, 1, 1])
                    with c_g1:
                        st.write(f"👩‍🏫 **{u_name}** | Lớp: `{u_class}` | TK: `{u_username}` | {status_badge}")
                    with c_g2:
                        if st.button("✏️ Sửa", key=f"edit_gv_btn_{idx}"):
                            st.session_state[f"editing_gv_{idx}"] = not st.session_state.get(f"editing_gv_{idx}", False)
                    with c_g3:
                        toggle_txt = "🔒 Khóa" if clean_key(u_status) == "active" else "🔓 Mở khóa"
                        if st.button(toggle_txt, key=f"toggle_gv_{idx}"):
                            new_st = "inactive" if clean_key(u_status) == "active" else "active"
                            st.session_state.users_df.loc[idx, 'status'] = new_st
                            if save_sheet_to_gas("Users", st.session_state.users_df):
                                st.success(f"Đã chuyển trạng thái TK **{u_name}** sang `{new_st}`!")
                                st.rerun()
                    with c_g4:
                        if st.button("🗑️ Xóa", key=f"del_gv_{idx}"):
                            st.session_state.users_df = st.session_state.users_df.drop(idx).reset_index(drop=True)
                            if save_sheet_to_gas("Users", st.session_state.users_df):
                                st.success(f"Đã xóa tài khoản giáo viên **{u_name}**!")
                                st.rerun()
                    
                    if st.session_state.get(f"editing_gv_{idx}", False):
                        with st.form(key=f"form_edit_gv_detail_{idx}"):
                            st.markdown(f"**Sửa thông tin cho Giáo viên: {u_name}**")
                            col_e1, col_e2, col_e3 = st.columns(3)
                            with col_e1: new_gv_class = st.selectbox("Khối Lớp:", TFA_CLASSES, index=TFA_CLASSES.index(u_class) if u_class in TFA_CLASSES else 0)
                            with col_e2: new_gv_name = st.text_input("Họ và tên:", value=u_name)
                            with col_e3: new_gv_pass = st.text_input("Mật khẩu mới:", value=str(row.get('password', row.get('Password', '123456'))))
                            btn_save_gv = st.form_submit_button("💾 Lưu Thay Đổi")
                            
                            if btn_save_gv:
                                st.session_state.users_df.loc[idx, 'name'] = new_gv_name.strip()
                                st.session_state.users_df.loc[idx, 'class_name'] = new_gv_class
                                st.session_state.users_df.loc[idx, 'password'] = new_gv_pass.strip()
                                if save_sheet_to_gas("Users", st.session_state.users_df):
                                    st.session_state[f"editing_gv_{idx}"] = False
                                    st.success("🎉 Đã cập nhật thông tin Giáo viên vĩnh viễn!")
                                    st.rerun()
                    st.markdown("<hr style='margin: 4px 0;'>", unsafe_allow_html=True)
            else:
                st.info("Cơ sở chưa có giáo viên nào.")

        elif main_menu == f"📊 2. Báo cáo EQ Cơ sở ({my_code})":
            st.subheader(f"📊 BÁO CÁO TỔNG HỢP EQ CƠ SỞ: {my_campus.upper()}")
            df_eval_raw = st.session_state.evaluations_df
            df_daily_raw = st.session_state.daily_logs_df
            
            st.markdown("##### 🔍 Bộ Lọc Dữ Liệu Báo Cáo Chuyên Sâu (Cơ Sở - Liên Thông 5 Cấp)")
            col_f1, col_f2, col_f3 = st.columns(3)
            with col_f1:
                ca_sel_class = st.selectbox("1. Chọn Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="ca_eval_class")
            with col_f2:
                ca_sel_year = st.selectbox("2. Chọn Năm Học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="ca_eval_year")
            with col_f3:
                ca_sel_term = st.selectbox("3. Chọn Kỳ / Tháng:", ["Tất cả kỳ/tháng", "Tháng 9", "Tháng 10", "Tháng 11", "Tháng 12", "Tháng 1", "Tháng 2", "Tháng 3", "Tháng 4", "Tháng 5", "Kỳ 1", "Kỳ 2"], key="ca_eval_term")
                
            col_f4, col_f5 = st.columns(2)
            u_df = st.session_state.users_df
            avail_teachers = ["Tất cả giáo viên"]
            if not u_df.empty:
                f_u = u_df[u_df["role"] == "teacher"]
                if my_code != "ALL":
                    f_u = f_u[f_u["campus_code"].astype(str).str.strip().str.upper() == my_code.upper()]
                if ca_sel_class != "Tất cả các lớp":
                    f_u = f_u[f_u["class_name"].apply(lambda v: is_class_match(v, ca_sel_class))]
                for _, u_r in f_u.iterrows():
                    t_n = str(u_r.get("name", u_r.get("username", ""))).strip()
                    if t_n and t_n not in avail_teachers: avail_teachers.append(t_n)
                    
            with col_f4:
                ca_sel_teacher = st.selectbox("4. Chọn Giáo Viên:", avail_teachers, key="ca_eval_teacher")
                
            s_df = st.session_state.students_df
            avail_students = ["Tất cả học sinh"]
            if not s_df.empty:
                if ca_sel_teacher != "Tất cả giáo viên":
                    s_df = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, ca_sel_teacher, ca_sel_teacher))]
                for _, s_r in s_df.iterrows():
                    st_n = str(s_r.get("student_name", "")).strip()
                    if st_n and st_n not in avail_students: avail_students.append(st_n)
            with col_f5:
                ca_sel_student = st.selectbox("5. Chọn Học Sinh:", avail_students, key="ca_eval_student")

            st.markdown("---")
            
            df_filtered_eval = filter_records_multilevel(
                df_eval_raw, campus_code=my_code, campus_name=my_campus,
                class_type=ca_sel_class, school_year=ca_sel_year, term_val=ca_sel_term,
                teacher_name=ca_sel_teacher, student_name=ca_sel_student
            )
            df_export = format_evaluations_export(df_filtered_eval)
            
            st.markdown("#### 📊 1. Báo Cáo Đánh Giá EQ 6 Tiêu Chí Cơ Sở (Đã Lưu)")
            st.dataframe(df_export, use_container_width=True)
            if not df_filtered_eval.empty:
                st.download_button(
                    "📥 Tải File Báo Cáo EQ Cơ Sở (.csv)",
                    df_export.to_csv(index=False).encode('utf-8-sig'),
                    f"Bao_Cao_EQ_{my_code}_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv"
                )
            else:
                st.info("ℹ️ Chưa ghi nhận đánh giá EQ 6 Tiêu chí chính thức phù hợp với bộ lọc này.")

            st.markdown("---")
            
            st.markdown("#### ⚡ 2. TỰ ĐỘNG TỔNG HỢP & XUẤT BÁO CÁO EQ TỪ NHẬT KÝ HẰNG NGÀY (DAILY LOGS)")
            st.caption("💡 Tính năng dành riêng cho BGH Cơ sở: Tự động gom Nhật ký ngày của trẻ do các cô nhập, ma trận hóa điểm 6 Tiêu chí & trích xuất minh chứng bối cảnh mà KHÔNG CẦN chờ Giáo viên phải bấm đánh giá.")
            
            df_filtered_daily = filter_records_multilevel(
                df_daily_raw, campus_code=my_code, campus_name=my_campus,
                class_type=ca_sel_class, school_year=ca_sel_year, term_val=ca_sel_term,
                teacher_name=ca_sel_teacher, student_name=ca_sel_student
            )
            
            if not df_filtered_daily.empty:
                auto_rows = []
                s_col = "student" if "student" in df_filtered_daily.columns else "Student"
                t_col = "teacher" if "teacher" in df_filtered_daily.columns else "Teacher"
                c_col = "campus" if "campus" in df_filtered_daily.columns else "Campus"
                cls_col = "class" if "class" in df_filtered_daily.columns else "Class"
                
                unique_pairs = df_filtered_daily[[s_col, t_col]].drop_duplicates()
                stt = 1
                for _, p_row in unique_pairs.iterrows():
                    st_name = str(p_row[s_col]).strip()
                    tc_name = str(p_row[t_col]).strip()
                    
                    mapped = auto_map_daily_to_criteria(st_name, tc_name, df_filtered_daily)
                    if mapped:
                        pair_logs = df_filtered_daily[
                            (df_filtered_daily[s_col].apply(clean_key) == clean_key(st_name)) & 
                            (df_filtered_daily[t_col].apply(clean_key) == clean_key(tc_name))
                        ]
                        cp_val = pair_logs.iloc[0].get(c_col, my_campus)
                        cl_val = pair_logs.iloc[0].get(cls_col, ca_sel_class)
                        
                        auto_rows.append({
                            "STT": stt,
                            "Tên học sinh": st_name,
                            "Giáo viên": tc_name,
                            "Cơ sở": cp_val,
                            "Lớp": cl_val,
                            "Năm học": ca_sel_year if ca_sel_year != "Tất cả năm học" else "2025 - 2026",
                            "Kỳ / Tháng": ca_sel_term if ca_sel_term != "Tất cả kỳ/tháng" else "Tháng hiện tại",
                            "Số ngày theo dõi": len(pair_logs),
                            "TC1": mapped["TC1"], "TC2": mapped["TC2"], "TC3": mapped["TC3"],
                            "TC4": mapped["TC4"], "TC5": mapped["TC5"], "TC6": mapped["TC6"],
                            "Điểm TB (PEQ)": mapped["P_EQ"],
                            "Nhóm Trạng Thái": mapped["Group_Clean"],
                            "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)": mapped["Context"],
                            "Kết luận xu hướng": mapped["Conclusion"],
                            "Kế hoạch tác động tiếp theo": mapped["Plan"]
                        })
                        stt += 1
                        
                if auto_rows:
                    df_auto_export = pd.DataFrame(auto_rows)
                    st.dataframe(df_auto_export, use_container_width=True)
                    st.download_button(
                        "📥 Tải Báo Cáo EQ Tự Động Từ Nhật Ký Ngày (.csv)",
                        df_auto_export.to_csv(index=False).encode('utf-8-sig'),
                        f"Bao_Cao_EQ_Tu_Dong_Nhat_Ky_Day_{my_code}_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv"
                    )
                else:
                    st.info("ℹ️ Chưa đủ dữ liệu Nhật ký hằng ngày để tự động tổng hợp báo cáo.")
            else:
                st.info("ℹ️ Không có dữ liệu Nhật ký cảm xúc hằng ngày phù hợp với bộ lọc hiện tại.")

        else:
            st.subheader(f"📈 BẢNG SO SÁNH XU HƯỚNG EQ CƠ SỞ: {my_campus.upper()}")
            c_col = "campus" if "campus" in st.session_state.comparisons_df.columns else "Campus"
            df_comp_c = filter_df_by_clean_col(st.session_state.comparisons_df, c_col, my_campus)
            df_comp_export = format_comparisons_export(df_comp_c)
            
            st.dataframe(df_comp_export, use_container_width=True)
            st.download_button(
                "📥 Xuất File CSV/Excel Bảng Xu Hướng EQ Cơ Sở",
                df_comp_export.to_csv(index=False).encode('utf-8-sig'),
                f"Bang_Xu_Huong_EQ_{my_code}_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv"
            )

    # =========================================================================
    # VAI TRÒ 3: GIÁO VIÊN TỪNG LỚP
    # =========================================================================
    else:
        main_menu = st.sidebar.radio("DANH MỤC GIÁO VIÊN:", [
            "🏫 1. Quản lý Học sinh",
            "📝 2. Nhật ký Cảm xúc Hằng ngày",
            "🎯 3. Đánh giá EQ 6 Tiêu chí",
            "📈 4. Bảng So Sánh & Xu Hướng EQ",
            "📊 5. Báo cáo & Xuất File Lớp"
        ])

        if main_menu == "🏫 1. Quản lý Học sinh":
            st.subheader("🏫 TỰ TẠO LỚP HỌC & QUẢN LÝ HỌC SINH")
            
            with st.form(key="form_update_class_name"):
                col_l1, col_l2 = st.columns(2)
                with col_l1: sel_class_type = st.selectbox("Chọn Khối lớp:", TFA_CLASSES)
                with col_l2: custom_class_name = st.text_input("Tên riêng của Lớp:", value=user_info.get("class_name", sel_class_type))
                btn_class = st.form_submit_button("💾 Cập Nhật Tên Lớp")
                if btn_class:
                    u_col = "username" if "username" in st.session_state.users_df.columns else "Username"
                    user_mask = st.session_state.users_df[u_col].apply(clean_key) == clean_key(user_key)
                    user_idx = st.session_state.users_df[user_mask].index
                    if not user_idx.empty:
                        st.session_state.users_df.loc[user_idx, "class_name"] = custom_class_name
                        if save_sheet_to_gas("Users", st.session_state.users_df):
                            st.success(f"🎉 Đã lưu tên lớp: **{custom_class_name}**")
                            st.rerun()

            st.markdown("---")
            
            with st.form(key="form_add_student", clear_on_submit=True):
                st.markdown("##### ➕ Thêm Học Sinh Mới")
                col_std1, col_std2 = st.columns([1.8, 2.2])
                with col_std1: new_student_val = st.text_input("Họ và tên học sinh mới:")
                with col_std2: new_student_note = st.text_input("📌 Ghi chú đặc biệt / Lưu ý về trẻ:", placeholder="VD: Cần hỗ trợ 1-1, dị ứng...")
                
                btn_std = st.form_submit_button("➕ Thêm Học Sinh")
                
                if btn_std:
                    clean_name = new_student_val.strip()
                    clean_note = new_student_note.strip()
                    if clean_name:
                        t_col = "teacher_user" if "teacher_user" in st.session_state.students_df.columns else "Teacher_User"
                        s_col = "student_name" if "student_name" in st.session_state.students_df.columns else "Student_Name"
                        
                        existing_mask = (
                            (st.session_state.students_df[t_col].apply(clean_key) == clean_key(user_key)) &
                            (st.session_state.students_df[s_col].apply(clean_key) == clean_key(clean_name))
                        )
                        if existing_mask.any():
                            st.session_state.students_df.loc[existing_mask, "student_note"] = clean_note
                        else:
                            new_std_row = pd.DataFrame([{
                                "teacher_user": clean_key(user_key),
                                "student_name": clean_name,
                                "student_note": clean_note
                            }])
                            st.session_state.students_df = pd.concat([st.session_state.students_df, new_std_row], ignore_index=True)
                            
                        st.session_state.students_df["_t_clean"] = st.session_state.students_df[t_col].apply(clean_key)
                        st.session_state.students_df["_s_clean"] = st.session_state.students_df[s_col].apply(clean_key)
                        st.session_state.students_df = st.session_state.students_df.drop_duplicates(subset=["_t_clean", "_s_clean"], keep="last").drop(columns=["_t_clean", "_s_clean"])
                        
                        if save_sheet_to_gas("Students", st.session_state.students_df):
                            st.success(f"🎉 Đã lưu vĩnh viễn bé **{clean_name}** vào danh sách lớp!")
                            st.rerun()

            st.markdown("---")
            st.markdown("##### 📋 Danh Sách Học Sinh Trong Lớp")
            
            t_col = "teacher_user" if "teacher_user" in st.session_state.students_df.columns else "Teacher_User"
            my_stds_df = filter_df_by_clean_col(st.session_state.students_df, t_col, user_key)
            
            if not my_stds_df.empty:
                for idx in my_stds_df.index:
                    row = st.session_state.students_df.loc[idx]
                    s_name = row.get('student_name', row.get('Student_Name', ''))
                    s_note = str(row.get('student_note', row.get('Student_Note', ''))).strip()
                    if pd.isna(s_note) or s_note.lower() in ["nan", "none"]: s_note = ""
                    
                    c_s1, c_s2, c_s3 = st.columns([3.2, 0.9, 0.9])
                    with c_s1:
                        st.write(f"👦/👧 **{s_name}**")
                        if s_note: st.markdown(f"<span class='note-badge'>📌 Ghi chú: {s_note}</span>", unsafe_allow_html=True)
                    with c_s2:
                        if st.button("✏️ Sửa", key=f"edit_std_{idx}"):
                            st.session_state[f"editing_std_{idx}"] = not st.session_state.get(f"editing_std_{idx}", False)
                    with c_s3:
                        if st.button("🗑️ Xóa", key=f"del_std_{idx}"):
                            st.session_state.students_df = st.session_state.students_df.drop(idx).reset_index(drop=True)
                            if save_sheet_to_gas("Students", st.session_state.students_df):
                                st.success(f"Đã xóa học sinh **{s_name}**!")
                                st.rerun()
                    
                    if st.session_state.get(f"editing_std_{idx}", False):
                        with st.form(key=f"form_edit_std_{idx}"):
                            st.markdown(f"**Chỉnh sửa thông tin bé: {s_name}**")
                            col_es1, col_es2 = st.columns(2)
                            with col_es1: new_name_val = st.text_input("Họ và tên:", value=s_name)
                            with col_es2: new_note_val = st.text_input("Ghi chú đặc biệt:", value=s_note)
                            btn_save_edit = st.form_submit_button("💾 Lưu Thay Đổi")
                            if btn_save_edit:
                                st.session_state.students_df.loc[idx, 'student_name'] = new_name_val.strip()
                                st.session_state.students_df.loc[idx, 'student_note'] = new_note_val.strip()
                                if save_sheet_to_gas("Students", st.session_state.students_df):
                                    st.session_state[f"editing_std_{idx}"] = False
                                    st.success(f"🎉 Đã cập nhật thông tin bé **{new_name_val.strip()}**!")
                                    st.rerun()
                    st.markdown("<hr style='margin: 4px 0;'>", unsafe_allow_html=True)
            else:
                st.info("Lớp chưa có học sinh nào.")

        elif main_menu == "📝 2. Nhật ký Cảm xúc Hằng ngày":
            st.subheader("📋 HỒ SƠ CẢM XÚC CÁ NHÂN (HẰNG NGÀY)")
            
            t_col = "teacher_user" if "teacher_user" in st.session_state.students_df.columns else "Teacher_User"
            s_col = "student_name" if "student_name" in st.session_state.students_df.columns else "Student_Name"
            
            my_stds_df = filter_df_by_clean_col(st.session_state.students_df, t_col, user_key)
            my_stds = my_stds_df[s_col].tolist() if not my_stds_df.empty and s_col in my_stds_df.columns else []
            
            if not my_stds:
                st.warning("⚠️ Lớp bạn chưa có học sinh. Vui lòng thêm học sinh ở Mục 1!")
            else:
                col_s1, col_s2, col_s3 = st.columns([1.5, 1.5, 1])
                with col_s1: std_select = st.selectbox("👦/👧 Chọn học sinh:", my_stds)
                with col_s2: log_date = st.date_input("🗓️ Chọn Ngày cần nhập / xem lại:", value=datetime.today())
                with col_s3:
                    std_match = my_stds_df[my_stds_df[s_col] == std_select] if not my_stds_df.empty and s_col in my_stds_df.columns else pd.DataFrame()
                    
                    if not std_match.empty:
                        n_col = "student_note" if "student_note" in std_match.columns else "Student_Note"
                        if n_col in std_match.columns:
                            val_note = std_match.iloc[0][n_col]
                            std_note_info = str(val_note).strip() if pd.notna(val_note) else ""
                        else:
                            std_note_info = ""
                        if std_note_info.lower() in ["nan", "none"]:
                            std_note_info = ""
                        
                        if std_note_info:
                            st.info(f"🏫 Lớp: **{user_info.get('class_name', 'Mầm')}**\n\n📌 **Lưu ý:** {std_note_info}")
                        else:
                            st.info(f"🏫 Lớp: **{user_info.get('class_name', 'Mầm')}**")
                    else:
                        st.info(f"🏫 Lớp: **{user_info.get('class_name', 'Mầm')}**")
                
                selected_date_str = log_date.strftime("%d/%m/%Y")
                
                d_df = st.session_state.daily_logs_df
                existing_log = None
                
                if not d_df.empty:
                    d_t_col = "teacher" if "teacher" in d_df.columns else "Teacher"
                    d_s_col = "student" if "student" in d_df.columns else "Student"
                    d_d_col = "date" if "date" in d_df.columns else "Date"
                    
                    match_log_mask = (
                        (d_df[d_t_col].apply(clean_key) == clean_key(user_info['name'])) &
                        (d_df[d_s_col].apply(clean_key) == clean_key(std_select)) &
                        (d_df[d_d_col].apply(clean_date_str) == selected_date_str)
                    )
                    
                    if match_log_mask.any():
                        existing_log = d_df[match_log_mask].iloc[-1]
                
                if existing_log is not None:
                    st.success(f"ℹ️ **Đã tìm thấy Nhật ký ngày {selected_date_str} của bé {std_select}.** Bạn có thể xem lại hoặc chỉnh sửa thông tin bên dưới rồi bấm Lưu!")
                else:
                    st.info(f"🗓️ Ngày **{selected_date_str}** chưa có nhật ký. Nhập thông tin bên dưới để tạo mới!")

                saved_details_json = {}
                saved_note_context = ""
                saved_note_interv = ""
                saved_summary = ""
                saved_trend = "Duy trì cảm xúc tích cực, vui vẻ cả ngày"
                saved_custom_trend = ""
                
                if existing_log is not None:
                    saved_note_context = str(existing_log.get("note", existing_log.get("Note", "")))
                    if saved_note_context.lower() in ["nan", "none"]: saved_note_context = ""
                    
                    saved_note_interv = str(existing_log.get("intervention", existing_log.get("Intervention", "")))
                    if saved_note_interv.lower() in ["nan", "none"]: saved_note_interv = ""
                    
                    raw_summary_val = str(existing_log.get("summary", existing_log.get("Summary", "")))
                    if raw_summary_val.lower() in ["nan", "none"]: raw_summary_val = ""
                    
                    if raw_summary_val.startswith("[") and "]" in raw_summary_val:
                        parts = raw_summary_val.split("]", 1)
                        trend_in_bracket = parts[0].replace("[", "").strip()
                        saved_summary = parts[1].strip()
                        
                        daily_trend_options_base = [
                            "Duy trì cảm xúc tích cực, vui vẻ cả ngày",
                            "Có xáo trộn nhỏ ở đầu ngày, nhanh chóng cân bằng",
                            "Tự tin, hào hứng tham gia các hoạt động nhóm",
                            "Hơi thu mình, rụt rè nhưng hợp tác khi cô khuyến khích",
                            "Dễ kích động, cần cô hỗ trợ xoa dịu và theo dõi sát"
                        ]
                        
                        if trend_in_bracket in daily_trend_options_base:
                            saved_trend = trend_in_bracket
                        else:
                            saved_trend = "Khác (Tự nhập nhận xét riêng...)"
                            saved_custom_trend = trend_in_bracket
                    else:
                        saved_summary = raw_summary_val

                    raw_json_str = str(existing_log.get("details_json", existing_log.get("Details_Json", "")))
                    if raw_json_str and raw_json_str.startswith("{"):
                        try:
                            saved_details_json = json.loads(raw_json_str)
                        except Exception:
                            saved_details_json = {}

                st.markdown("---")
                st.markdown("#### 1. Hoạt động trong ngày")
                
                routine_rows = []
                for r in TFA_ROUTINES:
                    r_item = {"Hoạt động": r}
                    
                    act_data = saved_details_json.get(r, {}) if saved_details_json else {}
                    active_emos = act_data.get("emotions", []) if isinstance(act_data, dict) else []
                    act_note = act_data.get("note", "") if isinstance(act_data, dict) else ""
                    
                    if not saved_details_json and existing_log is not None:
                        old_emos_text = str(existing_log.get("emotions", existing_log.get("Emotions", "")))
                        if r in old_emos_text:
                            for e_col in EMOTION_COLS:
                                e_name = e_col.split(" ")[0]
                                if e_name in old_emos_text:
                                    active_emos.append(e_col)

                    for e_col in EMOTION_COLS:
                        r_item[e_col] = True if e_col in active_emos else False
                        
                    r_item["Ghi chú chi tiết hành vi"] = act_note
                    routine_rows.append(r_item)
                
                df_routine_init = pd.DataFrame(routine_rows)
                
                dynamic_prefix = f"{clean_key(std_select)}_{selected_date_str.replace('/', '_')}"
                
                edited_routine_df = st.data_editor(
                    df_routine_init,
                    column_config={
                        "Hoạt động": st.column_config.TextColumn("Hoạt động trong ngày", disabled=True, width="medium"),
                        "Ghi chú chi tiết hành vi": st.column_config.TextColumn("Ghi chú bối cảnh", width="large")
                    },
                    hide_index=True, use_container_width=True, key=f"editor_{dynamic_prefix}"
                )
                
                st.markdown("---")

                daily_trend_options = [
                    "Duy trì cảm xúc tích cực, vui vẻ cả ngày",
                    "Có xáo trộn nhỏ ở đầu ngày, nhanh chóng cân bằng",
                    "Tự tin, hào hứng tham gia các hoạt động nhóm",
                    "Hơi thu mình, rụt rè nhưng hợp tác khi cô khuyến khích",
                    "Dễ kích động, cần cô hỗ trợ xoa dịu và theo dõi sát",
                    "Khác (Tự nhập nhận xét riêng...)"
                ]
                
                trend_index = daily_trend_options.index(saved_trend) if saved_trend in daily_trend_options else 5

                with st.form(key=f"daily_form_{dynamic_prefix}"):
                    col_o1, col_o2 = st.columns(2)
                    with col_o1: note_context = st.text_area("📌 Bối cảnh và biểu hiện nổi bật:", value=saved_note_context)
                    with col_o2: note_intervention = st.text_area("🤝 Can thiệp và hỗ trợ của giáo viên:", value=saved_note_interv)
                        
                    st.markdown("---")
                    col_d1, col_d2 = st.columns(2)
                    with col_d1:
                        sel_trend = st.selectbox(
                            "📈 Xu hướng cảm xúc chung trong ngày:", 
                            daily_trend_options, 
                            index=trend_index, 
                            key=f"trend_sel_{dynamic_prefix}"
                        )
                        
                        custom_trend_text = st.text_input(
                            "✍️ Nhập xu hướng riêng (khi chọn Khác):", 
                            value=saved_custom_trend, 
                            key=f"custom_trend_input_{dynamic_prefix}"
                        )
                            
                    with col_d2: daily_summary = st.text_area("💬 Nhận xét bổ sung của giáo viên:", value=saved_summary)
                    
                    btn_save_daily = st.form_submit_button("💾 LƯU HỒ SƠ CẢM XÚC HẰNG NGÀY")
                    
                    if btn_save_daily:
                        emotions_summary_list = []
                        details_dict = {}
                        for idx, row in edited_routine_df.iterrows():
                            act_name = row["Hoạt động"]
                            active_emos = [e_col for e_col in EMOTION_COLS if row[e_col] == True]
                            act_note = str(row["Ghi chú chi tiết hành vi"]).strip()
                            if active_emos or act_note:
                                e_str = ", ".join(active_emos) if active_emos else "Ghi nhận"
                                emotions_summary_list.append(f"{act_name}: {e_str}" + (f" ({act_note})" if act_note else ""))
                            details_dict[act_name] = {"emotions": active_emos, "note": act_note}
                        
                        full_emotions_str = " | ".join(emotions_summary_list) if emotions_summary_list else "Bình thường"
                        json_str = json.dumps(details_dict, ensure_ascii=False)
                        
                        final_trend_str = custom_trend_text.strip() if sel_trend == "Khác (Tự nhập nhận xét riêng...)" and custom_trend_text.strip() else sel_trend
                        
                        d_df = st.session_state.daily_logs_df
                        d_t_col = "teacher" if "teacher" in d_df.columns else "Teacher"
                        d_s_col = "student" if "student" in d_df.columns else "Student"
                        d_d_col = "date" if "date" in d_df.columns else "Date"
                        
                        existing_mask = (
                            (d_df[d_t_col].apply(clean_key) == clean_key(user_info['name'])) &
                            (d_df[d_s_col].apply(clean_key) == clean_key(std_select)) &
                            (d_df[d_d_col].apply(clean_date_str) == selected_date_str)
                        )
                        
                        if existing_mask.any():
                            st.session_state.daily_logs_df.loc[existing_mask, "emotions"] = full_emotions_str
                            st.session_state.daily_logs_df.loc[existing_mask, "note"] = note_context
                            st.session_state.daily_logs_df.loc[existing_mask, "intervention"] = note_intervention
                            st.session_state.daily_logs_df.loc[existing_mask, "summary"] = f"[{final_trend_str}] {daily_summary}"
                            st.session_state.daily_logs_df.loc[existing_mask, "details_json"] = json_str
                        else:
                            new_log = pd.DataFrame([{
                                "teacher": user_info['name'], "campus": user_info['campus'],
                                "class": user_info.get('class_name', 'Pre-school (3-4 tuổi)'),
                                "student": std_select, "date": selected_date_str,
                                "routine": "Toàn bộ hoạt động trong ngày", "emotions": full_emotions_str,
                                "note": note_context, "intervention": note_intervention,
                                "summary": f"[{final_trend_str}] {daily_summary}", "details_json": json_str
                            }])
                            st.session_state.daily_logs_df = pd.concat([st.session_state.daily_logs_df, new_log], ignore_index=True)
                        
                        st.session_state.daily_logs_df["_t"] = st.session_state.daily_logs_df[d_t_col].apply(clean_key)
                        st.session_state.daily_logs_df["_s"] = st.session_state.daily_logs_df[d_s_col].apply(clean_key)
                        st.session_state.daily_logs_df["_d"] = st.session_state.daily_logs_df[d_d_col].apply(clean_date_str)
                        st.session_state.daily_logs_df = st.session_state.daily_logs_df.drop_duplicates(subset=["_t", "_s", "_d"], keep="last").drop(columns=["_t", "_s", "_d"])

                        if save_sheet_to_gas("DailyLogs", st.session_state.daily_logs_df):
                            st.success(f"🎉 Đã lưu vĩnh viễn Hồ sơ cảm xúc ngày {selected_date_str} cho bé **{std_select}**!")
                            st.rerun()

        elif main_menu == "🎯 3. Đánh giá EQ 6 Tiêu chí":
            st.subheader("🎯 ĐÁNH GIÁ EQ 6 TIÊU CHÍ")
            
            t_col = "teacher_user" if "teacher_user" in st.session_state.students_df.columns else "Teacher_User"
            s_col = "student_name" if "student_name" in st.session_state.students_df.columns else "Student_Name"
            my_stds_df = filter_teacher_records(st.session_state.students_df, t_col, user_key, user_info['name'])
            raw_stds = my_stds_df[s_col].tolist() if not my_stds_df.empty and s_col in my_stds_df.columns else []
            
            if not raw_stds:
                st.warning("⚠️ Lớp bạn chưa có học sinh.")
            else:
                std_options = ["Tất cả học sinh / Cả lớp"] + raw_stds
                col_e1, col_e2, col_e3, col_e4 = st.columns([1.5, 1.2, 1.2, 1.2])
                with col_e1: std_eval = st.selectbox("Chọn học sinh:", std_options)
                with col_e2: eval_school_year = st.selectbox("Năm học:", SCHOOL_YEAR_OPTIONS, index=2)
                with col_e3: 
                    eval_month = st.selectbox("Chọn Tháng đánh giá:", [f"Tháng {m}" for m in range(1, 13)], index=8)
                    m_num = int(eval_month.replace('Tháng ', ''))
                    term = f"{eval_month} / Kỳ {1 if (m_num >= 9 or m_num == 1) else 2}"
                with col_e4:
                    eval_date_val = st.date_input("🗓️ Ngày đánh giá:", value=datetime.today())
                    eval_date_str = eval_date_val.strftime("%d/%m/%Y")
                    
                user_class_str = user_info.get('class_name', 'Kindergarten (4-5 tuổi)')
                if "Pre-school" in user_class_str or "3-4" in user_class_str: curr_age_group = "Pre-school (3-4 tuổi)"
                elif "Pre-primary" in user_class_str or "5-6" in user_class_str: curr_age_group = "Pre-primary (5-6 tuổi)"
                else: curr_age_group = "Kindergarten (4-5 tuổi)"
                
                st.info(f"📘 Bộ tiêu chí: **{curr_age_group}** | 📅 Ngày đánh giá: **{eval_date_str}** | 🏫 Năm học: **{eval_school_year}**")
                
                # TRƯỜNG HỢP 1: XEM & XUẤT ĐÁNH GIÁ EQ CẢ LỚP
                if std_eval == "Tất cả học sinh / Cả lớp":
                    st.markdown("---")
                    st.markdown(f"#### 📊 BẢNG KẾT QUẢ ĐÁNH GIÁ EQ 6 TIÊU CHÍ CẢ LỚP ({eval_month.upper()} - NĂM HỌC {eval_school_year})")
                    
                    class_eval_rows = []
                    for s_name in raw_stds:
                        # 1. Tìm trong evaluations_df đã lưu
                        e_found = None
                        if not st.session_state.evaluations_df.empty:
                            e_df_cur = st.session_state.evaluations_df
                            e_t_col = "teacher" if "teacher" in e_df_cur.columns else "Teacher"
                            e_s_col = "student" if "student" in e_df_cur.columns else "Student"
                            e_term_col = "term" if "term" in e_df_cur.columns else "Term"
                            e_y_col = "school_year" if "school_year" in e_df_cur.columns else "School_Year"
                            
                            c_mask = e_df_cur.apply(
                                lambda r: is_teacher_match(r.get(e_t_col), user_key, user_info['name']) and
                                          is_student_match(r.get(e_s_col), s_name) and
                                          is_term_match(r.get(e_term_col), term) and
                                          is_year_match(r.get(e_y_col), eval_school_year),
                                axis=1
                            )
                            if c_mask.any(): e_found = e_df_cur[c_mask].iloc[-1]
                            
                        if e_found is not None:
                            p_num = pd.to_numeric(e_found.get("p_eq", 0), errors='coerce') or 0.0
                            class_eval_rows.append({
                                "teacher": user_info['name'], "campus": user_info['campus'],
                                "class": user_info.get('class_name', curr_age_group), "student": s_name,
                                "school_year": eval_school_year, "term": term, "eval_date": e_found.get("eval_date", eval_date_str),
                                "tc1": e_found.get("tc1", 3), "tc2": e_found.get("tc2", 3), "tc3": e_found.get("tc3", 3),
                                "tc4": e_found.get("tc4", 3), "tc5": e_found.get("tc5", 3), "tc6": e_found.get("tc6", 3),
                                "p_eq": round(float(p_num), 2), "group_clean": e_found.get("group_clean", "DUY TRÌ"),
                                "context": e_found.get("context", ""), "conclusion": e_found.get("conclusion", ""),
                                "plan": e_found.get("plan", "")
                            })
                        else:
                            mapped_c = auto_map_daily_to_criteria(s_name, user_info['name'], st.session_state.daily_logs_df, eval_month=eval_month, eval_school_year=eval_school_year, teacher_key=user_key)
                            if mapped_c:
                                class_eval_rows.append({
                                    "teacher": user_info['name'], "campus": user_info['campus'],
                                    "class": user_info.get('class_name', curr_age_group), "student": s_name,
                                    "school_year": eval_school_year, "term": term, "eval_date": eval_date_str,
                                    "tc1": mapped_c["TC1"], "tc2": mapped_c["TC2"], "tc3": mapped_c["TC3"],
                                    "tc4": mapped_c["TC4"], "tc5": mapped_c["TC5"], "tc6": mapped_c["TC6"],
                                    "p_eq": mapped_c["P_EQ"], "group_clean": mapped_c["Group_Clean"],
                                    "context": mapped_c["Context"], "conclusion": mapped_c["Conclusion"],
                                    "plan": mapped_c["Plan"]
                                })
                            else:
                                class_eval_rows.append({
                                    "teacher": user_info['name'], "campus": user_info['campus'],
                                    "class": user_info.get('class_name', curr_age_group), "student": s_name,
                                    "school_year": eval_school_year, "term": term, "eval_date": eval_date_str,
                                    "tc1": 3, "tc2": 3, "tc3": 3, "tc4": 3, "tc5": 3, "tc6": 3,
                                    "p_eq": 3.0, "group_clean": "CẦN CẢI THIỆN",
                                    "context": "Chưa ghi nhận nhật ký trong tháng.",
                                    "conclusion": f"Bé {s_name} đang trong tiến trình quan sát.", "plan": "Tiếp tục theo dõi hằng ngày."
                                })
                                
                    df_class_eval = pd.DataFrame(class_eval_rows)
                    df_class_export = format_evaluations_export(df_class_eval)
                    st.dataframe(df_class_export, use_container_width=True)
                    
                    col_exp_c1, col_exp_c2 = st.columns(2)
                    with col_exp_c1:
                        class_xlsx = create_styled_evaluations_xlsx(
                            df_class_export, user_info.get('class_name', curr_age_group),
                            user_info['name'], user_info['campus'], eval_month, eval_school_year
                        )
                        st.download_button(
                            "📥 Xuất Bảng Đánh Giá EQ Cả Lớp (.xlsx - Chuẩn Mẫu Có Màu)",
                            class_xlsx,
                            f"Bao_Cao_EQ_Ca_Lop_{eval_month}_{eval_school_year}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                    with col_exp_c2:
                        class_csv = export_exact_evaluations_csv(
                            df_class_export, user_info.get('class_name', curr_age_group),
                            user_info['name'], user_info['campus'], eval_month, eval_school_year
                        )
                        st.download_button(
                            "📄 Xuất Bảng Đánh Giá EQ Cả Lớp (.csv)",
                            class_csv,
                            f"Bao_Cao_EQ_Ca_Lop_{eval_month}_{eval_school_year}_{datetime.today().strftime('%Y%m%d')}.csv",
                            "text/csv"
                        )
                        
                # TRƯỜNG HỢP 2: ĐÁNH GIÁ TỪNG HỌC SINH RIÊNG LẺ
                else:
                    eval_key = f"{clean_key(std_eval)}_{clean_key(term)}_{clean_key(eval_school_year)}"
                    
                    # 1. Tra cứu xem bé đã có bản lưu chính thức trước đó chưa
                    existing_eval = None
                    e_df = st.session_state.evaluations_df
                    if not e_df.empty:
                        e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
                        e_s_col = "student" if "student" in e_df.columns else "Student"
                        e_term_col = "term" if "term" in e_df.columns else "Term"
                        e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
                        
                        match_eval_mask = e_df.apply(
                            lambda r: is_teacher_match(r.get(e_t_col), user_key, user_info['name']) and
                                      is_student_match(r.get(e_s_col), std_eval) and
                                      is_term_match(r.get(e_term_col), term) and
                                      is_year_match(r.get(e_y_col), eval_school_year),
                            axis=1
                        )
                        if match_eval_mask.any():
                            existing_eval = e_df[match_eval_mask].iloc[-1]
                            
                    if existing_eval is not None:
                        st.success(f"ℹ️ **Đã tìm thấy Bảng Đánh Giá EQ {term} của bé {std_eval}.** Bạn có thể xem lại hoặc chỉnh sửa thông tin bên dưới rồi bấm Lưu!")
                    else:
                        st.info(f"🗓️ Bé **{std_eval}** chưa có đánh giá chính thức cho **{term} ({eval_school_year})**. Tham khảo gợi ý hệ thống hoặc nhập mới bên dưới!")
                        
                    # 2. KHỐI 1: GỢI Ý ĐÁNH GIÁ TỰ ĐỘNG TỪ HỆ THỐNG
                    st.markdown("---")
                    st.markdown("#### 🤖 1. PHÂN TÍCH & GỢI Ý TỰ ĐỘNG TỪ HỆ THỐNG (Theo Nhật Ký Cảm Xúc Tháng)")
                    
                    mapped_res = auto_map_daily_to_criteria(std_eval, user_info['name'], st.session_state.daily_logs_df, eval_month=eval_month, eval_school_year=eval_school_year, teacher_key=user_key)
                    
                    if mapped_res is not None:
                        col_sys1, col_sys2, col_sys3 = st.columns([1.5, 1.2, 1.3])
                        with col_sys1:
                            st.write(f"📊 **Điểm TB gợi ý (P_EQ):** `{mapped_res['P_EQ']}`")
                            st.write(f"🏷️ **Nhóm trạng thái đề xuất:** `{mapped_res['Group_Clean']}`")
                        with col_sys2:
                            st.write(f"• **TC1:** Mức {mapped_res['TC1']} | • **TC2:** Mức {mapped_res['TC2']}")
                            st.write(f"• **TC3:** Mức {mapped_res['TC3']} | • **TC4:** Mức {mapped_res['TC4']}")
                        with col_sys3:
                            st.write(f"• **TC5:** Mức {mapped_res['TC5']} | • **TC6:** Mức {mapped_res['TC6']}")
                            
                        with st.expander("🔍 Xem Toàn Bộ Minh Chứng Hành Vi Đã Trích Xuất Cả Tháng", expanded=False):
                            st.text_area("Minh chứng tháng:", value=mapped_res["Context"], height=160, disabled=True, key=f"sys_ctx_{eval_key}")
                            st.text_area("Kết luận gợi ý:", value=mapped_res["Conclusion"], height=70, disabled=True, key=f"sys_cnc_{eval_key}")
                            st.text_area("Kế hoạch gợi ý:", value=mapped_res["Plan"], height=70, disabled=True, key=f"sys_pln_{eval_key}")
                            
                        if st.button("📋 SAO CHÉP TOÀN BỘ GỢI Ý HỆ THỐNG SANG PHIẾU ĐÁNH GIÁ CỦA CÔ"):
                            st.session_state[f"radio_tc1_{eval_key}"] = mapped_res["TC1"]
                            st.session_state[f"radio_tc2_{eval_key}"] = mapped_res["TC2"]
                            st.session_state[f"radio_tc3_{eval_key}"] = mapped_res["TC3"]
                            st.session_state[f"radio_tc4_{eval_key}"] = mapped_res["TC4"]
                            st.session_state[f"radio_tc5_{eval_key}"] = mapped_res["TC5"]
                            st.session_state[f"radio_tc6_{eval_key}"] = mapped_res["TC6"]
                            st.session_state[f"ctx_{eval_key}"] = mapped_res["Context"]
                            st.session_state[f"cnc_{eval_key}"] = mapped_res["Conclusion"]
                            st.session_state[f"pln_{eval_key}"] = mapped_res["Plan"]
                            st.success("🎉 Đã sao chép toàn bộ gợi ý sang phiếu đánh giá chính thức của cô!")
                            st.rerun()
                    else:
                        st.warning(f"⚠️ Chưa ghi nhận dữ liệu Nhật ký hằng ngày nào của bé **{std_eval}** trong **{eval_month}**. Cô có thể tự chấm điểm theo quan sát lớp ở phần 2 bên dưới.")

                    # 3. KHỐI 2: PHIẾU ĐÁNH GIÁ CHÍNH THỨC CỦA GIÁO VIÊN
                    st.markdown("---")
                    st.markdown("#### 👩‍🏫 2. PHIẾU ĐÁNH GIÁ CHÍNH THỨC CỦA GIÁO VIÊN (Cô Trực Tiếp Xác Nhận & Quyết Định)")
                    
                    # Xác định giá trị mặc định từ bản lưu cũ hoặc session
                    def get_def_tc(tc_name):
                        if f"radio_{tc_name}_{eval_key}" in st.session_state:
                            return int(st.session_state[f"radio_{tc_name}_{eval_key}"])
                        if existing_eval is not None:
                            val = pd.to_numeric(existing_eval.get(tc_name, 3), errors='coerce')
                            if pd.notna(val) and val in [1, 2, 3, 4]: return int(val)
                        return 3
                        
                    def_tc1 = get_def_tc("tc1")
                    def_tc2 = get_def_tc("tc2")
                    def_tc3 = get_def_tc("tc3")
                    def_tc4 = get_def_tc("tc4")
                    def_tc5 = get_def_tc("tc5")
                    def_tc6 = get_def_tc("tc6")
                    
                    curr_crit_map = CRITERIA_DATA.get(curr_age_group, CRITERIA_DATA["Kindergarten (4-5 tuổi)"])
                    col_c1, col_c2 = st.columns(2)
                    opts = [1, 2, 3, 4]
                    
                    with col_c1:
                        st.markdown("##### 1. TC1: Nhận biết cảm xúc bản thân")
                        tc1_val = st.radio("Chọn Mức cho TC1:", options=opts, index=def_tc1-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc1_{eval_key}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC1'][tc1_val]}")
                        
                        st.markdown("##### 2. TC2: Gọi tên và diễn đạt cảm xúc")
                        tc2_val = st.radio("Chọn Mức cho TC2:", options=opts, index=def_tc2-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc2_{eval_key}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC2'][tc2_val]}")
                        
                        st.markdown("##### 3. TC3: Điều chỉnh và kiểm soát cảm xúc")
                        tc3_val = st.radio("Chọn Mức cho TC3:", options=opts, index=def_tc3-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc3_{eval_key}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC3'][tc3_val]}")

                    with col_c2:
                        st.markdown("##### 4. TC4: Đồng cảm và quan hệ xã hội")
                        tc4_val = st.radio("Chọn Mức cho TC4:", options=opts, index=def_tc4-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc4_{eval_key}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC4'][tc4_val]}")
                        
                        st.markdown("##### 5. TC5: Ảnh hưởng môi trường đến cảm xúc")
                        tc5_val = st.radio("Chọn Mức cho TC5:", options=opts, index=def_tc5-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc5_{eval_key}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC5'][tc5_val]}")
                        
                        st.markdown("##### 6. TC6: Phản ứng khi cảm xúc được công nhận")
                        tc6_val = st.radio("Chọn Mức cho TC6:", options=opts, index=def_tc6-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc6_{eval_key}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC6'][tc6_val]}")

                    peq = round((tc1_val + tc2_val + tc3_val + tc4_val + tc5_val + tc6_val) / 6.0, 2)
                    group_clean = "DUY TRÌ" if peq >= 3.2 else ("CẦN CẢI THIỆN" if peq >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")
                    
                    st.markdown("---")
                    def_ctx = st.session_state.get(f"ctx_{eval_key}", "")
                    if not def_ctx and existing_eval is not None:
                        def_ctx = str(existing_eval.get("context", ""))
                    if not def_ctx:
                        def_ctx = f"Dựa trên theo dõi {term}: Bé tham gia sinh hoạt cùng cô và các bạn."
                        
                    def_cnc = st.session_state.get(f"cnc_{eval_key}", "")
                    if not def_cnc and existing_eval is not None:
                        def_cnc = str(existing_eval.get("conclusion", ""))
                    if not def_cnc:
                        def_cnc = f"Bé {std_eval} thuộc nhóm {group_clean} (PEQ={peq}). Tiến trình phát triển cảm xúc tốt."
                        
                    def_pln = st.session_state.get(f"pln_{eval_key}", "")
                    if not def_pln and existing_eval is not None:
                        def_pln = str(existing_eval.get("plan", ""))
                    if not def_pln:
                        def_pln = "Tiếp tục đồng hành, gợi ý bé gọi tên cảm xúc và hỗ trợ phát triển kỹ năng xã hội."
                        
                    context_input = st.text_area("Bối cảnh / Minh chứng điển hình của Cô:", value=def_ctx, key=f"in_ctx_{eval_key}")
                    conclusion_input = st.text_area("Kết luận xu hướng phát triển chính thức:", value=def_cnc, key=f"in_cnc_{eval_key}")
                    plan_input = st.text_area("Kế hoạch tác động tiếp theo của Cô:", value=def_pln, key=f"in_pln_{eval_key}")
                    
                    col_save_btn, col_exp_btn = st.columns([1.5, 1.5])
                    with col_save_btn:
                        if st.button("💾 Lưu Bảng Đánh Giá Chính Thức Lên Google Sheets"):
                            e_df = st.session_state.evaluations_df
                            e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
                            e_s_col = "student" if "student" in e_df.columns else "Student"
                            e_term_col = "term" if "term" in e_df.columns else "Term"
                            e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
                            
                            existing_mask = e_df.apply(
                                lambda r: is_teacher_match(r.get(e_t_col), user_key, user_info['name']) and
                                          is_student_match(r.get(e_s_col), std_eval) and
                                          is_term_match(r.get(e_term_col), term) and
                                          is_year_match(r.get(e_y_col), eval_school_year),
                                axis=1
                            )
                            
                            if existing_mask.any():
                                st.session_state.evaluations_df.loc[existing_mask, "eval_date"] = eval_date_str
                                st.session_state.evaluations_df.loc[existing_mask, "tc1"] = tc1_val
                                st.session_state.evaluations_df.loc[existing_mask, "tc2"] = tc2_val
                                st.session_state.evaluations_df.loc[existing_mask, "tc3"] = tc3_val
                                st.session_state.evaluations_df.loc[existing_mask, "tc4"] = tc4_val
                                st.session_state.evaluations_df.loc[existing_mask, "tc5"] = tc5_val
                                st.session_state.evaluations_df.loc[existing_mask, "tc6"] = tc6_val
                                st.session_state.evaluations_df.loc[existing_mask, "p_eq"] = peq
                                st.session_state.evaluations_df.loc[existing_mask, "group_clean"] = group_clean
                                st.session_state.evaluations_df.loc[existing_mask, "context"] = context_input
                                st.session_state.evaluations_df.loc[existing_mask, "conclusion"] = conclusion_input
                                st.session_state.evaluations_df.loc[existing_mask, "plan"] = plan_input
                            else:
                                new_eval = pd.DataFrame([{
                                    "teacher": user_info['name'], "campus": user_info['campus'],
                                    "class": user_info.get('class_name', curr_age_group), "student": std_eval,
                                    "school_year": eval_school_year, "term": term, "eval_date": eval_date_str,
                                    "tc1": tc1_val, "tc2": tc2_val, "tc3": tc3_val, "tc4": tc4_val, "tc5": tc5_val, "tc6": tc6_val,
                                    "p_eq": peq, "group_clean": group_clean,
                                    "context": context_input, "conclusion": conclusion_input, "plan": plan_input
                                }])
                                st.session_state.evaluations_df = pd.concat([st.session_state.evaluations_df, new_eval], ignore_index=True)
                                
                            st.session_state.evaluations_df["_t"] = st.session_state.evaluations_df[e_t_col].apply(clean_key)
                            st.session_state.evaluations_df["_s"] = st.session_state.evaluations_df[e_s_col].apply(clean_key)
                            st.session_state.evaluations_df["_term"] = st.session_state.evaluations_df[e_term_col].astype(str).str.strip()
                            st.session_state.evaluations_df["_y"] = st.session_state.evaluations_df[e_y_col].astype(str).str.strip()
                            st.session_state.evaluations_df = st.session_state.evaluations_df.drop_duplicates(subset=["_t", "_s", "_term", "_y"], keep="last").drop(columns=["_t", "_s", "_term", "_y"])

                            if save_sheet_to_gas("Evaluations", st.session_state.evaluations_df):
                                st.success(f"🎉 Đã lưu vĩnh viễn đánh giá EQ cho bé **{std_eval}**!")
                                st.rerun()

                    with col_exp_btn:
                        single_eval_df = pd.DataFrame([{
                            "teacher": user_info['name'], "campus": user_info['campus'],
                            "class": user_info.get('class_name', curr_age_group), "student": std_eval,
                            "school_year": eval_school_year, "term": term, "eval_date": eval_date_str,
                            "tc1": tc1_val, "tc2": tc2_val, "tc3": tc3_val, "tc4": tc4_val, "tc5": tc5_val, "tc6": tc6_val,
                            "p_eq": peq, "group_clean": group_clean,
                            "context": context_input, "conclusion": conclusion_input, "plan": plan_input
                        }])
                        single_export = format_evaluations_export(single_eval_df)
                        single_xlsx = create_styled_evaluations_xlsx(
                            single_export, user_info.get('class_name', curr_age_group),
                            user_info['name'], user_info['campus'], eval_month, eval_school_year
                        )
                        st.download_button(
                            f"📄 Xuất Phiếu Đánh Giá Riêng Cho Bé {std_eval} (.xlsx)",
                            single_xlsx,
                            f"Phieu_Danh_Gia_EQ_{std_eval}_{eval_date_val.strftime('%Y%m%d')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )

        elif main_menu == "📈 4. Bảng So Sánh & Xu Hướng EQ":
            st.subheader("📈 BẢNG SO SÁNH & XÁC NHẬN XU HƯỚNG PHÁT TRIỂN EQ")
            
            t_col = "teacher_user" if "teacher_user" in st.session_state.students_df.columns else "Teacher_User"
            s_col = "student_name" if "student_name" in st.session_state.students_df.columns else "Student_Name"
            my_stds_df = filter_teacher_records(st.session_state.students_df, t_col, user_key, user_info['name'])
            raw_stds = my_stds_df[s_col].tolist() if not my_stds_df.empty and s_col in my_stds_df.columns else []
            
            if not raw_stds:
                st.warning("⚠️ Lớp bạn chưa có học sinh.")
            else:
                std_comp_options = ["Tất cả học sinh / Cả lớp"] + raw_stds
                col_cmp_hdr1, col_cmp_hdr2, col_cmp_hdr3 = st.columns([1.5, 1.2, 1.3])
                with col_cmp_hdr1: std_comp = st.selectbox("👦/👧 Chọn học sinh cần so sánh:", std_comp_options)
                with col_cmp_hdr2: comp_school_year = st.selectbox("Năm học:", SCHOOL_YEAR_OPTIONS, index=2)
                with col_cmp_hdr3:
                    comp_date_val = st.date_input("🗓️ Ngày lập so sánh:", value=datetime.today())
                    comp_date_str = comp_date_val.strftime("%d/%m/%Y")
                    
                comp_type = st.radio("📌 Chọn hình thức so sánh:", ["So sánh 2 Kỳ (Kỳ 1 vs Kỳ 2)", "So sánh giữa 2 Tháng bất kỳ"], horizontal=True)
                col_cmp1, col_cmp2 = st.columns(2)
                
                if "2 Kỳ" in comp_type:
                    period_1_label, period_2_label = "Kỳ 1 (Tháng 9 - 12)", "Kỳ 2 (Tháng 1 - 5)"
                else:
                    month_list = [f"Tháng {m}" for m in range(1, 13)]
                    with col_cmp1: period_1_label = st.selectbox("Đợt 1:", month_list, index=0)
                    with col_cmp2: period_2_label = st.selectbox("Đợt 2:", month_list, index=1)
                
                # TRƯỜNG HỢP 1: SO SÁNH & XUẤT CHO CẢ LỚP
                if std_comp == "Tất cả học sinh / Cả lớp":
                    st.markdown("---")
                    st.markdown(f"#### 📊 BẢNG XU HƯỚNG PHÁT TRIỂN EQ CẢ LỚP (SO SÁNH {period_1_label.upper()} VS {period_2_label.upper()} - NĂM HỌC {comp_school_year})")
                    st.caption("*(Bảng này so sánh kết quả giữa 2 tháng (hoặc 2 kỳ) để đưa ra nhận định về sự tiến bộ)*")
                    
                    class_comp_rows = []
                    for s_name in raw_stds:
                        rec1 = get_eval_record_for_period(s_name, user_info['name'], period_1_label, comp_school_year, user_key=user_key)
                        rec2 = get_eval_record_for_period(s_name, user_info['name'], period_2_label, comp_school_year, user_key=user_key)
                        
                        s1 = rec1["score"]
                        s2 = rec2["score"]
                        d_val = round(s2 - s1, 2)
                        tr_tag = "TIẾN BỘ VƯỢT BẬC" if d_val >= 0.5 else ("TIẾN BỘ" if d_val > 0 else ("DUY TRÌ ÔN ĐỊNH" if d_val == 0 else "CẦN LƯU Ý (THỤT LÙI)"))
                        
                        c_text = rec2.get("conclusion", "")
                        if not c_text: c_text = f"Bé {s_name} có xu hướng {tr_tag.lower()} từ {period_1_label} sang {period_2_label}."
                        p_text = rec2.get("plan", "")
                        if not p_text: p_text = "Tiếp tục đồng hành hỗ trợ bé."
                        
                        class_comp_rows.append({
                            "teacher": user_info['name'], "campus": user_info['campus'],
                            "class": user_info.get('class_name', 'Kindergarten (4-5 tuổi)'), "student": s_name,
                            "school_year": comp_school_year, "comp_type": comp_type,
                            "period_1": period_1_label, "period_2": period_2_label,
                            "score_term1": s1, "score_term2": s2,
                            "delta": d_val, "trend": tr_tag,
                            "conclusion": c_text, "plan": p_text, "comp_date": comp_date_str
                        })
                        
                    df_class_comp = pd.DataFrame(class_comp_rows)
                    df_class_comp_export = format_comparisons_export(df_class_comp)
                    st.dataframe(df_class_comp_export, use_container_width=True)
                    
                    st.markdown("##### 📊 Bảng Thống Kê Chỉ Số Biến Thiên Toàn Lớp")
                    st.table(calculate_class_stats(df_class_comp))
                    
                    col_save_ca, col_exp_ca = st.columns([1.5, 1.5])
                    with col_save_ca:
                        if st.button("💾 Lưu Bảng So Sánh Cả Lớp Lên Google Sheets"):
                            for r_c in class_comp_rows:
                                new_c_df = pd.DataFrame([r_c])
                                st.session_state.comparisons_df = pd.concat([st.session_state.comparisons_df, new_c_df], ignore_index=True)
                            
                            c_t_col = "teacher" if "teacher" in st.session_state.comparisons_df.columns else "Teacher"
                            c_s_col = "student" if "student" in st.session_state.comparisons_df.columns else "Student"
                            c_p1_col = "period_1" if "period_1" in st.session_state.comparisons_df.columns else "Period_1"
                            c_p2_col = "period_2" if "period_2" in st.session_state.comparisons_df.columns else "Period_2"
                            
                            st.session_state.comparisons_df["_t"] = st.session_state.comparisons_df[c_t_col].apply(clean_key)
                            st.session_state.comparisons_df["_s"] = st.session_state.comparisons_df[c_s_col].apply(clean_key)
                            st.session_state.comparisons_df["_p1"] = st.session_state.comparisons_df[c_p1_col].astype(str).str.strip()
                            st.session_state.comparisons_df["_p2"] = st.session_state.comparisons_df[c_p2_col].astype(str).str.strip()
                            st.session_state.comparisons_df = st.session_state.comparisons_df.drop_duplicates(subset=["_t", "_s", "_p1", "_p2"], keep="last").drop(columns=["_t", "_s", "_p1", "_p2"])
                            
                            if save_sheet_to_gas("Comparisons", st.session_state.comparisons_df):
                                st.success("🎉 Đã lưu vĩnh viễn Bảng So Sánh Cả Lớp lên Google Sheets!")
                                st.rerun()
                                
                    with col_exp_ca:
                        ca_xlsx = create_styled_comparisons_xlsx(
                            df_class_comp_export, user_info.get('class_name', 'Kindergarten (4-5 tuổi)'),
                            user_info['name'], user_info['campus'], comp_school_year, period_1_label, period_2_label
                        )
                        st.download_button(
                            "📊 Xuất Bảng Xu Hướng EQ Cả Lớp (.xlsx - Chuẩn Mẫu Có Màu)",
                            ca_xlsx,
                            f"Bang_Xu_Huong_EQ_Ca_Lop_{comp_school_year}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                        
                # TRƯỜNG HỢP 2: SO SÁNH TỪNG HỌC SINH RIÊNG LẺ
                else:
                    rec1 = get_eval_record_for_period(std_comp, user_info['name'], period_1_label, comp_school_year, user_key=user_key)
                    rec2 = get_eval_record_for_period(std_comp, user_info['name'], period_2_label, comp_school_year, user_key=user_key)
                    
                    st.info(f"🔗 **Tự động liên thông từ Mục 3:** Điểm {period_1_label}: **{rec1['score']}** | Điểm {period_2_label}: **{rec2['score']}**")
                    
                    col_cmp_s1, col_cmp_s2, col_cmp_s3 = st.columns(3)
                    with col_cmp_s1: score_t1 = st.number_input(f"Điểm {period_1_label}:", min_value=1.0, max_value=4.0, value=float(rec1['score']), step=0.1)
                    with col_cmp_s2: score_t2 = st.number_input(f"Điểm {period_2_label}:", min_value=1.0, max_value=4.0, value=float(rec2['score']), step=0.1)
                    with col_cmp_s3:
                        delta_score = round(score_t2 - score_t1, 2)
                        trend_tag = "TIẾN BỘ VƯỢT BẬC" if delta_score >= 0.5 else ("TIẾN BỘ" if delta_score > 0 else ("DUY TRÌ ÔN ĐỊNH" if delta_score == 0 else "CẦN LƯU Ý (THỤT LÙI)"))
                        st.metric("Biến thiên (Delta):", f"{delta_score:+.2f}", delta=trend_tag)
                        
                    def_comp_c = rec2.get("conclusion", "")
                    if not def_comp_c: def_comp_c = f"Bé {std_comp} có xu hướng {trend_tag.lower()} giữa {period_1_label} và {period_2_label}."
                    def_comp_p = rec2.get("plan", "")
                    if not def_comp_p: def_comp_p = "Tiếp tục đồng hành và hỗ trợ trẻ phát triển cảm xúc."
                    
                    c_input = st.text_area("Kết luận xu hướng:", value=def_comp_c)
                    p_input = st.text_area("Kế hoạch tác động tiếp theo:", value=def_comp_p)
                    
                    col_save_cmp, col_exp_cmp = st.columns([1.5, 1.5])
                    with col_save_cmp:
                        if st.button("💾 Lưu Bảng So Sánh Xu Hướng EQ"):
                            c_df = st.session_state.comparisons_df
                            c_t_col = "teacher" if "teacher" in c_df.columns else "Teacher"
                            c_s_col = "student" if "student" in c_df.columns else "Student"
                            c_type_col = "comp_type" if "comp_type" in c_df.columns else "Comp_Type"
                            c_p1_col = "period_1" if "period_1" in c_df.columns else "Period_1"
                            c_p2_col = "period_2" if "period_2" in c_df.columns else "Period_2"
                            
                            existing_mask = (
                                (c_df[c_t_col].apply(clean_key) == clean_key(user_info['name'])) &
                                (c_df[c_s_col].apply(clean_key) == clean_key(std_comp)) &
                                (c_df[c_type_col].astype(str).str.strip() == str(comp_type).strip()) &
                                (c_df[c_p1_col].astype(str).str.strip() == str(period_1_label).strip()) &
                                (c_df[c_p2_col].astype(str).str.strip() == str(period_2_label).strip())
                            )
                            
                            if existing_mask.any():
                                st.session_state.comparisons_df.loc[existing_mask, "comp_date"] = comp_date_str
                                st.session_state.comparisons_df.loc[existing_mask, "score_term1"] = score_t1
                                st.session_state.comparisons_df.loc[existing_mask, "score_term2"] = score_t2
                                st.session_state.comparisons_df.loc[existing_mask, "delta"] = delta_score
                                st.session_state.comparisons_df.loc[existing_mask, "trend"] = trend_tag
                                st.session_state.comparisons_df.loc[existing_mask, "conclusion"] = c_input
                                st.session_state.comparisons_df.loc[existing_mask, "plan"] = p_input
                            else:
                                new_comp = pd.DataFrame([{
                                    "teacher": user_info['name'], "campus": user_info['campus'],
                                    "class": user_info.get('class_name', 'Kindergarten (4-5 tuổi)'), "student": std_comp,
                                    "school_year": comp_school_year, "comp_type": comp_type,
                                    "period_1": period_1_label, "period_2": period_2_label,
                                    "score_term1": score_t1, "score_term2": score_t2,
                                    "delta": delta_score, "trend": trend_tag,
                                    "conclusion": c_input, "plan": p_input, "comp_date": comp_date_str
                                }])
                                st.session_state.comparisons_df = pd.concat([st.session_state.comparisons_df, new_comp], ignore_index=True)
                                
                            st.session_state.comparisons_df["_t"] = st.session_state.comparisons_df[c_t_col].apply(clean_key)
                            st.session_state.comparisons_df["_s"] = st.session_state.comparisons_df[c_s_col].apply(clean_key)
                            st.session_state.comparisons_df["_p1"] = st.session_state.comparisons_df[c_p1_col].astype(str).str.strip()
                            st.session_state.comparisons_df["_p2"] = st.session_state.comparisons_df[c_p2_col].astype(str).str.strip()
                            st.session_state.comparisons_df = st.session_state.comparisons_df.drop_duplicates(subset=["_t", "_s", "_p1", "_p2"], keep="last").drop(columns=["_t", "_s", "_p1", "_p2"])

                            if save_sheet_to_gas("Comparisons", st.session_state.comparisons_df):
                                st.success(f"🎉 Đã lưu Bảng So Sánh Xu Hướng EQ cho bé **{std_comp}**!")
                                st.rerun()

                    with col_exp_cmp:
                        single_comp_df = pd.DataFrame([{
                            "teacher": user_info['name'], "campus": user_info['campus'],
                            "class": user_info.get('class_name', 'Kindergarten (4-5 tuổi)'), "student": std_comp,
                            "school_year": comp_school_year, "comp_type": comp_type,
                            "period_1": period_1_label, "period_2": period_2_label,
                            "score_term1": score_t1, "score_term2": score_t2,
                            "delta": delta_score, "trend": trend_tag,
                            "conclusion": c_input, "plan": p_input, "comp_date": comp_date_str
                        }])
                        single_export_cmp = format_comparisons_export(single_comp_df)
                        single_xlsx = create_styled_comparisons_xlsx(
                            single_export_cmp, user_info.get('class_name', 'Kindergarten (4-5 tuổi)'),
                            user_info['name'], user_info['campus'], comp_school_year, period_1_label, period_2_label
                        )
                        st.download_button(
                            f"📄 Xuất Bảng So Sánh Bé {std_comp} (.xlsx)",
                            single_xlsx,
                            f"Bang_So_Sanh_EQ_{std_comp}_{comp_date_val.strftime('%Y%m%d')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )

        else:
            st.subheader("📊 BÁO CÁO TỔNG HỢP EQ VÀ XU HƯỚNG CỦA LỚP")
            
            t_col = "teacher" if "teacher" in st.session_state.evaluations_df.columns else "Teacher"
            df_my_eval = filter_df_by_clean_col(st.session_state.evaluations_df, t_col, user_info['name'])
            df_my_eval_export = format_evaluations_export(df_my_eval)
            
            st.markdown("##### 1. Bảng Đánh Giá EQ 6 Tiêu Chí Của Lớp")
            st.dataframe(df_my_eval_export, use_container_width=True)
            
            if not df_my_eval.empty:
                render_eq_charts(df_my_eval, f"LỚP {user_info.get('class_name', '')}")
            
            st.markdown("---")
            st.markdown("##### 2. Bảng Xu Hướng & So Sánh EQ Của Lớp")
            
            tc_col = "teacher" if "teacher" in st.session_state.comparisons_df.columns else "Teacher"
            df_my_comp = filter_df_by_clean_col(st.session_state.comparisons_df, tc_col, user_info['name'])
            df_my_comp_export = format_comparisons_export(df_my_comp)
            
            st.dataframe(df_my_comp_export, use_container_width=True)
            st.markdown("##### 📊 Thống Kê Biến Thiên EQ Toàn Lớp")
            st.table(calculate_class_stats(df_my_comp))
            
            col_dwn1, col_dwn2 = st.columns(2)
            with col_dwn1:
                eval_xlsx_l = create_styled_evaluations_xlsx(df_my_eval_export, user_info.get('class_name', 'Lớp'), user_info['name'], user_info['campus'], 'Cả Năm', '2026 - 2027')
                st.download_button(
                    "📥 Xuất Bảng Tổng Hợp EQ Lớp (.xlsx - Chuẩn Mẫu Có Màu)",
                    eval_xlsx_l,
                    f"Bao_Cao_EQ_Lop_{user_info['name']}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            with col_dwn2:
                comp_xlsx_l = create_styled_comparisons_xlsx(df_my_comp_export, user_info.get('class_name', 'Lớp'), user_info['name'], user_info['campus'], '2026 - 2027', 'Đợt 1', 'Đợt 2')
                st.download_button(
                    "📥 Xuất Bảng Xu Hướng EQ Lớp (.xlsx - Chuẩn Mẫu Có Màu)",
                    comp_xlsx_l,
                    f"Bang_Xu_Huong_EQ_Lop_{user_info['name']}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
