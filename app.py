import re
import streamlit as st
import pandas as pd
import requests
import os
import json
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

def get_gas_sheet_rows(gas_data, sheet_name):
    """ Tìm và lấy danh sách dòng dữ liệu từ gas_data """
    if not isinstance(gas_data, dict):
        return []
    clean_target = str(sheet_name).strip().lower().replace(" ", "").replace("_", "")
    for k, v in gas_data.items():
        clean_k = str(k).strip().lower().replace(" ", "").replace("_", "")
        if clean_k in [clean_target, clean_target + "s", "sheet" + clean_target]:
            if isinstance(v, list): return v
            elif isinstance(v, dict): return [v]
    for sub_key in ["data", "result", "sheets", "payload"]:
        if sub_key in gas_data and isinstance(gas_data[sub_key], dict):
            return get_gas_sheet_rows(gas_data[sub_key], sheet_name)
    return []

def remove_accents(input_str):
    if not input_str: return ''
    s = str(input_str).strip()
    s = re.sub(r'[àáảãạăằắẳẵặâầấẩẫậ]', 'a', s)
    s = re.sub(r'[ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬ]', 'A', s)
    s = re.sub(r'[èéẻẽẹêềếểễệ]', 'e', s)
    s = re.sub(r'[ÈÉẺẼẸÊỀẾỂỄỆ]', 'E', s)
    s = re.sub(r'[ìíỉĩị]', 'i', s)
    s = re.sub(r'[ÌÍỈĨỊ]', 'I', s)
    s = re.sub(r'[òóỏõọôồốổỗộơờớởỡợ]', 'o', s)
    s = re.sub(r'[ÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢ]', 'O', s)
    s = re.sub(r'[ùúủũụưừứửữự]', 'u', s)
    s = re.sub(r'[ÙÚỦŨỤƯỪỨỬỮỰ]', 'U', s)
    s = re.sub(r'[ỳýỷỹỵ]', 'y', s)
    s = re.sub(r'[ỲÝỶỸỴ]', 'Y', s)
    s = re.sub(r'[đ]', 'd', s)
    s = re.sub(r'[Đ]', 'D', s)
    return s

def clean_dict_key(k):
    if not k: return ''
    s = remove_accents(str(k)).lower()
    return re.sub(r'[^a-z0-9]', '', s)

def get_row_value(row_dict, target_keys, default=""):
    if not isinstance(row_dict, dict) or not row_dict:
        return default
    clean_map = {clean_dict_key(k): str(v).strip() if v is not None else "" for k, v in row_dict.items()}
    for tk in target_keys:
        clean_tk = clean_dict_key(tk)
        if clean_tk in clean_map and clean_map[clean_tk] not in ["", "nan", "none"]:
            return clean_map[clean_tk]
    return default

def is_campus_match(val_in_df, target_campus_code, target_campus_name):
    if not target_campus_code or target_campus_code in ['ALL', 'Tất cả cơ sở', 'Tất cả', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return False
    v_str = str(val_in_df).strip()
    if not v_str:
        return False
    v_clean = remove_accents(v_str).lower()
    t_clean = remove_accents(str(target_campus_name)).lower()
    if target_campus_code.lower() in v_clean or v_clean in t_clean or t_clean in v_clean:
        return True
    campus_keywords = {
        'HD': ['ha do', 'hado', 'cat lai'],
        'HL': ['him lam', 'himlam', 'tan hung'],
        'DBM': ['duong bach mai', 'bach mai', 'chanh hung', 'quan 8'],
        'LVS': ['le van sy', 'phu nhuan'],
        'TTL': ['tran thi ly', 'hoa cuong', 'da nang']
    }
    for kw in campus_keywords.get(target_campus_code, []):
        if kw in v_clean:
            return True
    return False

def is_class_match(val_in_df, target_class):
    if not target_class or target_class in ['Tất cả khối lớp', 'Tất cả lớp', 'Tất cả các lớp', 'ALL', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return False
    v_clean = remove_accents(str(val_in_df)).lower()
    t_clean = remove_accents(str(target_class)).lower()
    if v_clean == t_clean or t_clean in v_clean or v_clean in t_clean:
        return True
    if '3-4' in t_clean and ('3-4' in v_clean or 'pre-school' in v_clean or 'preschool' in v_clean or 'mam' in v_clean):
        return True
    if '4-5' in t_clean and ('4-5' in v_clean or 'kindergarten' in v_clean or 'choi' in v_clean):
        return True
    if '5-6' in t_clean and ('5-6' in v_clean or 'pre-primary' in v_clean or 'preprimary' in v_clean or 'la' in v_clean):
        return True
    return False

def is_year_match(val_in_df, target_year):
    if not target_year or str(target_year).strip().lower() in ["tất cả", "tất cả năm học", "all", ""]:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return True
    v_str = str(val_in_df).strip()
    if not v_str:
        return True
    v = clean_key(v_str).replace(" ", "")
    t = clean_key(target_year).replace(" ", "")
    return v == t or v in t or t in v

def is_teacher_match(val_in_df, target_teacher_user, target_teacher_name):
    if not target_teacher_user or target_teacher_user in ['Tất cả giáo viên', 'ALL', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return False
    v_str = str(val_in_df).strip()
    if not v_str:
        return False
    v_clean = clean_key(v_str)
    t_u_clean = clean_key(target_teacher_user)
    t_n_clean = clean_key(target_teacher_name)
    if v_clean in [t_u_clean, t_n_clean]:
        return True
    v_acc = remove_accents(v_str).lower()
    t_acc = remove_accents(str(target_teacher_name)).lower()
    return v_acc == t_acc or t_acc in v_acc or v_acc in t_acc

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
    if v_clean == t_clean:
        return True
    v_acc = remove_accents(v_str).lower()
    t_acc = remove_accents(str(target_student_name)).lower()
    return v_acc == t_acc or t_acc in v_acc or v_acc in t_acc

def is_term_match(val_in_df, target_term):
    if not target_term or str(target_term).strip().lower() in ["tất cả", "tất cả kỳ/tháng", "tất cả tháng", "all", ""]:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return False
    v = clean_key(val_in_df).replace(" ", "")
    if not v:
        return False
    t = clean_key(target_term).replace(" ", "")
    v_digits = re.findall(r'\d+', v)
    t_digits = re.findall(r'\d+', t)
    if v_digits and t_digits:
        return v_digits[0] == t_digits[0]
    if v == t or (len(v) >= 3 and (v in t or t in v)):
        return True
    return False

def filter_teacher_records(df, teacher_col, user_key, user_name):
    if df is None or df.empty or teacher_col not in df.columns:
        return pd.DataFrame()
    mask = df[teacher_col].apply(lambda v: is_teacher_match(v, user_key, user_name))
    return df[mask]

def find_logo_path():
    for candidate in [
        "/workspace/knowledge/Logo_TFA_Ver2.1_.png",
        "Logo_TFA_Ver2.1_.png",
        "logo.png",
        "Logo.png",
        "Logo TFA Ver2.1 .png"
    ]:
        if os.path.exists(candidate):
            return candidate
    return None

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
        /* THIẾT KẾ CARD ĐĂNG NHẬP LIỀN KHỐI CHUẨN ĐẸP */
        form[data-testid="stForm"] {
            background-color: #FFFFFF;
            padding: 24px 20px;
            border-radius: 16px;
            border: 2px solid #FFE082;
            box-shadow: 0 8px 24px rgba(0,0,0,0.06);
        }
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

LOGO_FILE = find_logo_path() or "logo.png"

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
    """ Tự động phân tích toàn bộ nhật ký trong tháng được chọn, không cắt ngắn và không cố định Mức 3 """
    if daily_df is None or daily_df.empty:
        return None

    t_col = "teacher" if "teacher" in daily_df.columns else "Teacher"
    s_col = "student" if "student" in daily_df.columns else "Student"
    date_col = "date" if "date" in daily_df.columns else "Date"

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
            try: return int(parts[2])*10000 + int(parts[1])*100 + int(parts[0])
            except Exception: pass
        return 0

    std_logs['_sort_key'] = std_logs[date_col].apply(parse_sort_key)
    std_logs = std_logs.sort_values(by='_sort_key')

    neg_emotions_count = 0
    pos_emotions_count = 0
    total_logs = len(std_logs)

    context_evidences = []
    tc5_signals = []
    tc4_signals = []
    tc3_signals = []

    emo_col = "emotions" if "emotions" in std_logs.columns else "Emotions"
    note_col = "note" if "note" in std_logs.columns else "Note"
    interv_col = "intervention" if "intervention" in std_logs.columns else "Intervention"

    for _, row in std_logs.iterrows():
        emotions_text = str(row.get(emo_col, ''))
        note = str(row.get(note_col, '')).strip()
        interv = str(row.get(interv_col, '')).strip()
        dt_str = clean_date_str(row.get(date_col, ''))

        has_neg = any(neg_e in emotions_text for neg_e in ["Buồn", "Giận", "Lo lắng"])
        has_pos = any(pos_e in emotions_text for pos_e in ["Vui", "Hào hứng", "Yêu thương", "Tự hào"])

        if has_neg: neg_emotions_count += 1
        if has_pos: pos_emotions_count += 1

        if any(r_key in emotions_text for r_key in ["Đón trẻ", "Trả trẻ", "Tình huống phát sinh"]):
            if any(neg_e in emotions_text for neg_e in ["Giận", "Buồn", "Lo lắng"]):
                tc5_signals.append(1 if any(w in note.lower() for w in ["khóc", "ăn vạ", "la"]) else 2)
            else:
                tc5_signals.append(4 if any(w in note.lower() for w in ["tự giác", "chủ động", "vui vẻ"]) else 3)

        if any(r_key in emotions_text for r_key in ["Hoạt động chiều", "Hoạt động có chủ đích", "Ăn trưa", "Ăn xế"]):
            if any(pos_e in emotions_text for pos_e in ["Yêu thương", "Tự hào"]) or any(w in note.lower() for w in ["an ủi", "chia sẻ", "giúp bạn"]):
                tc4_signals.append(4 if any(w in note.lower() for w in ["chủ động", "hòa giải", "quan tâm"]) else 3)
            elif "Giận" in emotions_text or "đánh" in note.lower() or "tranh đồ" in note.lower():
                tc4_signals.append(1 if any(w in note.lower() for w in ["đánh", "cắn", "giật"]) else 2)

        if interv:
            if any(w in interv.lower() for w in ["tự dịu", "góc bình tĩnh", "nhắc nhẹ là nghe", "ngay"]):
                tc3_signals.append(4)
            elif any(w in interv.lower() for w in ["ôm", "dỗ", "nhắc"]):
                tc3_signals.append(3 if any(w in interv.lower() for w in ["ngoan", "nghe lời"]) else 2)
            elif any(w in interv.lower() for w in ["khóc lâu", "không nghe", "khó dỗ", "bùng nổ"]):
                tc3_signals.append(1)

        if note or interv or has_neg or has_pos:
            ev_item = f"• {dt_str}: {emotions_text}"
            if note: ev_item += f" | Bối cảnh: {note}"
            if interv: ev_item += f" | Cô hỗ trợ: {interv}"
            context_evidences.append(ev_item)

    if tc3_signals:
        auto_tc3 = round(sum(tc3_signals) / len(tc3_signals))
    else:
        auto_tc3 = 1 if neg_emotions_count > total_logs * 0.4 else (2 if neg_emotions_count > 0 else 3)

    auto_tc1 = 1 if neg_emotions_count > total_logs * 0.5 else (2 if neg_emotions_count > 2 else (4 if pos_emotions_count > total_logs * 0.7 else 3))
    auto_tc2 = auto_tc1
    auto_tc4 = round(sum(tc4_signals) / len(tc4_signals)) if tc4_signals else (4 if pos_emotions_count > total_logs * 0.6 else 3)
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
    month_tag = f" ({eval_month})" if eval_month else ""
    auto_context = f"Dựa trên {total_logs} ngày theo dõi hằng ngày trong tháng{month_tag}:\n{evidence_str}"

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
        "Context": auto_context, "Conclusion": auto_conclusion, "Plan": auto_plan,
        "Evidence_List": context_evidences, "Total_Logs": total_logs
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


# -----------------------------------------------------------------------------
# 🛠️ HÀM BỔ SUNG: BỘ LỌC ĐA CẤP & TỔNG HỢP BÁO CÁO TỰ ĐỘNG TỪ NHẬT KÝ NGÀY
# -----------------------------------------------------------------------------
def remove_accents(input_str):
    if not input_str: return ''
    s = str(input_str).strip()
    s = re.sub(r'[àáảãạăằắẳẵặâầấẩẫậ]', 'a', s)
    s = re.sub(r'[ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬ]', 'A', s)
    s = re.sub(r'[èéẻẽẹêềếểễệ]', 'e', s)
    s = re.sub(r'[ÈÉẺẼẸÊỀẾỂỄỆ]', 'E', s)
    s = re.sub(r'[ìíỉĩị]', 'i', s)
    s = re.sub(r'[ÌÍỈĨỊ]', 'I', s)
    s = re.sub(r'[òóỏõọôồốổỗộơờớởỡợ]', 'o', s)
    s = re.sub(r'[ÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢ]', 'O', s)
    s = re.sub(r'[ùúủũụưừứửữự]', 'u', s)
    s = re.sub(r'[ÙÚỦŨỤƯỪỨỬỮỰ]', 'U', s)
    s = re.sub(r'[ỳýỷỹỵ]', 'y', s)
    s = re.sub(r'[ỲÝỶỸỴ]', 'Y', s)
    s = re.sub(r'[đ]', 'd', s)
    s = re.sub(r'[Đ]', 'D', s)
    return s

def clean_dict_key(k):
    return remove_accents(str(k)).lower().replace(' ', '').replace('_', '').replace('-', '').replace('/', '')

def get_row_value(row_dict, target_keys, default=''):
    if not isinstance(row_dict, dict):
        return default
    clean_dict = {clean_dict_key(k): str(v).strip() if v is not None else '' for k, v in row_dict.items()}
    for tk in target_keys:
        ck = clean_dict_key(tk)
        if ck in clean_dict and clean_dict[ck] != '':
            return clean_dict[ck]
    return default

def is_campus_match(val_in_df, target_campus_code, target_campus_name):
    if not target_campus_name or target_campus_name in ['Tất cả cơ sở', 'ALL', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return False
    v_str = str(val_in_df).strip()
    if not v_str:
        return False
    v_clean = clean_key(v_str)
    t_name_clean = clean_key(target_campus_name)
    t_code_clean = clean_key(target_campus_code)
    if v_clean in [t_name_clean, t_code_clean]:
        return True
    if len(v_clean) >= 2 and len(t_name_clean) >= 2 and (v_clean in t_name_clean or t_name_clean in v_clean):
        return True
    return False

def is_class_match(val_in_df, target_class):
    if not target_class or target_class in ['Tất cả các lớp', 'Tất cả', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return True
    v_str = str(val_in_df).strip()
    if not v_str:
        return True
    v_clean = clean_key(v_str)
    t_clean = clean_key(target_class)
    if v_clean == t_clean or v_clean in t_clean or t_clean in v_clean:
        return True
    return False

def is_year_match(val_in_df, target_year):
    if not target_year or target_year in ['Tất cả năm học', 'ALL', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return True
    v_str = str(val_in_df).strip()
    if not v_str:
        return True
    v_clean = clean_key(v_str)
    t_clean = clean_key(target_year)
    return v_clean == t_clean or t_clean in v_clean or v_clean in t_clean

def is_term_match(val_in_df, target_term):
    if not target_term or target_term in ['Tất cả kỳ/tháng', 'ALL', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return True
    v_str = str(val_in_df).strip()
    if not v_str:
        return True
    v_clean = clean_key(v_str)
    t_clean = clean_key(target_term)
    if v_clean == t_clean or t_clean in v_clean or v_clean in t_clean:
        return True
    m_target = re.search(r'\d+', t_clean)
    m_val = re.search(r'\d+', v_clean)
    if m_target and m_val and m_target.group(0) == m_val.group(0):
        return True
    return False

def is_teacher_match(val_in_df, target_teacher_user, target_teacher_name):
    if not target_teacher_name or target_teacher_name in ['Tất cả giáo viên', 'ALL', '']:
        return True
    if val_in_df is None or pd.isna(val_in_df):
        return False
    v_str = str(val_in_df).strip()
    if not v_str:
        return False
    v_clean = clean_key(v_str)
    u_clean = clean_key(target_teacher_user)
    n_clean = clean_key(target_teacher_name)
    if v_clean in [u_clean, n_clean]:
        return True
    if len(v_clean) >= 3 and len(n_clean) >= 3 and (v_clean in n_clean or n_clean in v_clean):
        return True
    return False

def is_student_match(val_in_df, target_student_name):
    if not target_student_name or target_student_name in ['Tất cả học sinh', 'ALL', '']:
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
    return False

def filter_records_multilevel(df, campus_code='', campus_name='', class_type='', school_year='', term_val='', teacher_user='', teacher_name='', student_name=''):
    if df is None or df.empty:
        return pd.DataFrame()
    mask = pd.Series(True, index=df.index)
    
    campus_col = next((c for c in ['campus', 'campus_code', 'Campus', 'Campus_Code', 'cơsở', 'mãcơsở'] if c in df.columns), None)
    if campus_col:
        mask = mask & df[campus_col].apply(lambda v: is_campus_match(v, campus_code, campus_name))
        
    class_col = next((c for c in ['class', 'class_name', 'Class', 'Class_Name', 'lớp', 'khốilớp'] if c in df.columns), None)
    if class_col:
        mask = mask & df[class_col].apply(lambda v: is_class_match(v, class_type))
        
    year_col = next((c for c in ['school_year', 'School_Year', 'nămhọc'] if c in df.columns), None)
    if year_col:
        mask = mask & df[year_col].apply(lambda v: is_year_match(v, school_year))
        
    term_col = next((c for c in ['term', 'Term', 'kỳ', 'tháng', 'kỳ/tháng'] if c in df.columns), None)
    if term_col:
        mask = mask & df[term_col].apply(lambda v: is_term_match(v, term_val))
        
    teacher_col = next((c for c in ['teacher', 'teacher_user', 'Teacher', 'giáoviên', 'têngiáoviên'] if c in df.columns), None)
    if teacher_col:
        mask = mask & df[teacher_col].apply(lambda v: is_teacher_match(v, teacher_user, teacher_name))
        
    student_col = next((c for c in ['student', 'student_name', 'Student', 'họcsinh', 'tênhọcsinh', 'tênbé'] if c in df.columns), None)
    if student_col:
        mask = mask & df[student_col].apply(lambda v: is_student_match(v, student_name))
        
    return df[mask]

def synthesize_daily_logs_report(daily_df, campus_code='', campus_name='', class_type='', school_year='', term_val='', teacher_user='', teacher_name='', student_name=''):
    if daily_df is None or daily_df.empty:
        return pd.DataFrame()
        
    filtered_logs = filter_records_multilevel(
        daily_df, campus_code=campus_code, campus_name=campus_name,
        class_type=class_type, school_year=school_year, term_val=term_val,
        teacher_user=teacher_user, teacher_name=teacher_name, student_name=student_name
    )
    if filtered_logs.empty:
        return pd.DataFrame()
        
    student_col = next((c for c in ['student', 'student_name', 'Student', 'họcsinh', 'tênhọcsinh'] if c in filtered_logs.columns), 'student')
    teacher_col = next((c for c in ['teacher', 'Teacher', 'giáoviên'] if c in filtered_logs.columns), 'teacher')
    
    unique_students = filtered_logs[student_col].dropna().unique()
    synth_rows = []
    
    for idx, st_name in enumerate(unique_students, 1):
        st_logs = filtered_logs[filtered_logs[student_col] == st_name]
        if st_logs.empty: continue
        
        t_name = st_logs[teacher_col].iloc[0] if teacher_col in st_logs.columns else teacher_name
        c_name = st_logs['campus'].iloc[0] if 'campus' in st_logs.columns else campus_name
        cl_name = st_logs['class'].iloc[0] if 'class' in st_logs.columns else class_type
        
        mapped = auto_map_daily_to_criteria(st_name, t_name, st_logs)
        if mapped:
            synth_rows.append({
                'STT': idx,
                'Ngày đánh giá': datetime.today().strftime('%d/%m/%Y'),
                'Tên học sinh': st_name,
                'Lớp': cl_name if cl_name else 'Kindergarten (4-5 tuổi)',
                'Cơ sở': c_name if c_name else 'Cơ sở TFA Hà Đô',
                'Giáo viên': t_name,
                'Năm học': school_year if school_year else '2026-2027',
                'Kỳ / Tháng': term_val if term_val else 'Tháng ' + str(datetime.today().month),
                'TC1': mapped.get('TC1', 3),
                'TC2': mapped.get('TC2', 3),
                'TC3': mapped.get('TC3', 3),
                'TC4': mapped.get('TC4', 3),
                'TC5': mapped.get('TC5', 3),
                'TC6': mapped.get('TC6', 3),
                'Điểm TB (PEQ)': mapped.get('P_EQ', 3.0),
                'Nhóm Trạng Thái': mapped.get('Group_Clean', 'DUY TRÌ PHÁT TRIỂN (CÂN BẰNG)'),
                'Bối cảnh/Minh chứng điển hình (hành vi cụ thể)': mapped.get('Context', ''),
                'Kết luận xu hướng': mapped.get('Conclusion', ''),
                'Kế hoạch tác động tiếp theo': mapped.get('Plan', '')
            })
            
    return pd.DataFrame(synth_rows)

def normalize_users_df(raw_rows, default_users_df):
    if not raw_rows:
        return default_users_df
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        row_clean = {}
        for k, v in r.items():
            k_clean = str(k).strip().lower().replace(" ", "").replace("_", "")
            val_clean = str(v).strip() if v is not None else ""
            if k_clean in ["username", "user", "tk", "tendangnhap", "taikhoan"]: row_clean["username"] = val_clean
            elif k_clean in ["password", "pass", "matkhau"]: row_clean["password"] = val_clean
            elif k_clean in ["name", "hoten", "tengiaovien", "ten"]: row_clean["name"] = val_clean
            elif k_clean in ["role", "vaitro"]: row_clean["role"] = val_clean
            elif k_clean in ["campuscode", "macoso", "code"]: row_clean["campus_code"] = val_clean
            elif k_clean in ["campus", "coso"]: row_clean["campus"] = val_clean
            elif k_clean in ["classname", "class", "lop"]: row_clean["class_name"] = val_clean
            elif k_clean in ["status", "trangthai"]: row_clean["status"] = val_clean
            else: row_clean[str(k).strip().lower()] = val_clean
        norm_rows.append(row_clean)
    df = pd.DataFrame(norm_rows)
    for c in ["username", "password", "name", "role", "campus_code", "campus", "class_name", "status"]:
        if c not in df.columns: df[c] = ""
    all_df = pd.concat([default_users_df, df], ignore_index=True)
    all_df["_u_clean"] = all_df["username"].apply(clean_key)
    all_df = all_df[all_df["_u_clean"] != ""].drop_duplicates(subset=["_u_clean"], keep="last").drop(columns=["_u_clean"])
    return all_df

def normalize_students_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=["teacher_user", "student_name", "student_note"])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        row_clean = {}
        for k, v in r.items():
            k_clean = str(k).strip().lower().replace(" ", "").replace("_", "")
            val_clean = str(v).strip() if v is not None else ""
            if k_clean in ["teacheruser", "teacher", "teacherusername", "tuser", "user", "giaovien", "tkgiaovien"]:
                row_clean["teacher_user"] = clean_key(val_clean)
            elif k_clean in ["studentname", "student", "sname", "tenhocsinh", "hocsinh", "tenbe", "be"]:
                row_clean["student_name"] = val_clean
            elif k_clean in ["studentnote", "note", "ghichu", "luuy"]:
                row_clean["student_note"] = val_clean
            else:
                row_clean[str(k).strip().lower()] = val_clean
        norm_rows.append(row_clean)
    df = pd.DataFrame(norm_rows)
    for c in ["teacher_user", "student_name", "student_note"]:
        if c not in df.columns: df[c] = ""
    return df

def normalize_evaluations_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=["teacher", "campus", "class", "student", "school_year", "term", "eval_date", "tc1", "tc2", "tc3", "tc4", "tc5", "tc6", "p_eq", "group_clean", "context", "conclusion", "plan"])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        row_clean = {str(k).strip().lower().replace(" ", "").replace("_", ""): str(v).strip() if v is not None else "" for k, v in r.items()}
        std_row = {}
        std_row["teacher"] = row_clean.get("teacher", row_clean.get("giaovien", ""))
        std_row["campus"] = row_clean.get("campus", row_clean.get("coso", ""))
        std_row["class"] = row_clean.get("class", row_clean.get("lop", ""))
        std_row["student"] = row_clean.get("student", row_clean.get("hocsinh", row_clean.get("tenbe", "")))
        std_row["school_year"] = row_clean.get("schoolyear", row_clean.get("namhoc", ""))
        std_row["term"] = row_clean.get("term", row_clean.get("ky", ""))
        std_row["eval_date"] = row_clean.get("evaldate", row_clean.get("ngay", ""))
        std_row["tc1"] = row_clean.get("tc1", "0")
        std_row["tc2"] = row_clean.get("tc2", "0")
        std_row["tc3"] = row_clean.get("tc3", "0")
        std_row["tc4"] = row_clean.get("tc4", "0")
        std_row["tc5"] = row_clean.get("tc5", "0")
        std_row["tc6"] = row_clean.get("tc6", "0")
        std_row["p_eq"] = row_clean.get("peq", row_clean.get("peqscore", "0"))
        std_row["group_clean"] = row_clean.get("groupclean", row_clean.get("nhom", ""))
        std_row["context"] = row_clean.get("context", row_clean.get("boicanh", ""))
        std_row["conclusion"] = row_clean.get("conclusion", row_clean.get("ketluan", ""))
        std_row["plan"] = row_clean.get("plan", row_clean.get("kehoach", ""))
        norm_rows.append(std_row)
    return pd.DataFrame(norm_rows)

def normalize_dailylogs_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=["teacher", "campus", "class", "student", "date", "routine", "emotions", "note", "intervention", "summary", "details_json"])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        row_clean = {str(k).strip().lower().replace(" ", "").replace("_", ""): str(v).strip() if v is not None else "" for k, v in r.items()}
        std_row = {
            "teacher": row_clean.get("teacher", row_clean.get("giaovien", "")),
            "campus": row_clean.get("campus", row_clean.get("coso", "")),
            "class": row_clean.get("class", row_clean.get("lop", "")),
            "student": row_clean.get("student", row_clean.get("hocsinh", "")),
            "date": row_clean.get("date", row_clean.get("ngay", "")),
            "routine": row_clean.get("routine", row_clean.get("hoatdong", "")),
            "emotions": row_clean.get("emotions", row_clean.get("camxuc", "")),
            "note": row_clean.get("note", row_clean.get("ghichu", "")),
            "intervention": row_clean.get("intervention", row_clean.get("canthiep", "")),
            "summary": row_clean.get("summary", row_clean.get("nhanxet", "")),
            "details_json": row_clean.get("detailsjson", row_clean.get("details", ""))
        }
        norm_rows.append(std_row)
    return pd.DataFrame(norm_rows)

def normalize_comparisons_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=["teacher", "campus", "class", "student", "school_year", "comp_type", "period_1", "period_2", "score_term1", "score_term2", "delta", "trend", "conclusion", "plan", "comp_date"])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        row_clean = {str(k).strip().lower().replace(" ", "").replace("_", ""): str(v).strip() if v is not None else "" for k, v in r.items()}
        std_row = {
            "teacher": row_clean.get("teacher", row_clean.get("giaovien", "")),
            "campus": row_clean.get("campus", row_clean.get("coso", "")),
            "class": row_clean.get("class", row_clean.get("lop", "")),
            "student": row_clean.get("student", row_clean.get("hocsinh", "")),
            "school_year": row_clean.get("schoolyear", row_clean.get("namhoc", "")),
            "comp_type": row_clean.get("comptype", row_clean.get("loaisosanh", "")),
            "period_1": row_clean.get("period1", row_clean.get("dot1", "")),
            "period_2": row_clean.get("period2", row_clean.get("dot2", "")),
            "score_term1": row_clean.get("scoreterm1", row_clean.get("diemdot1", "0")),
            "score_term2": row_clean.get("scoreterm2", row_clean.get("diemdot2", "0")),
            "delta": row_clean.get("delta", row_clean.get("bienthien", "0")),
            "trend": row_clean.get("trend", row_clean.get("xuhuong", "")),
            "conclusion": row_clean.get("conclusion", row_clean.get("ketluan", "")),
            "plan": row_clean.get("plan", row_clean.get("kehoach", "")),
            "comp_date": row_clean.get("compdate", row_clean.get("ngay", ""))
        }
        norm_rows.append(std_row)
    return pd.DataFrame(norm_rows)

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
def create_styled_evaluations_xlsx(df, class_name, teacher_name, campus_name, month_name, school_year):
    """ Tạo file Excel Bảng Đánh Giá EQ 6 Tiêu Chí chuẩn màu sắc TFA, font, viền và công thức chân trang """
    import io
    output = io.BytesIO()
    if not OPENPYXL_AVAILABLE:
        return df.to_csv(index=False).encode('utf-8-sig')
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Danh_Gia_EQ_Lop"
    ws.views.sheetView[0].showGridLines = True

    tfa_yellow = "FFC107"
    border_thin = Border(
        left=Side(style='thin', color='D3D3D3'), right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'), bottom=Side(style='thin', color='D3D3D3')
    )
    border_header = Border(
        left=Side(style='thin', color='BDBDBD'), right=Side(style='thin', color='BDBDBD'),
        top=Side(style='medium', color='BDBDBD'), bottom=Side(style='medium', color='BDBDBD')
    )

    ws.merge_cells('A1:M1')
    c1 = ws['A1']
    c1.value = f"BẢNG KẾT QUẢ TỔNG HỢP & PHÂN TÍCH XU HƯỚNG EQ CỦA TRẺ ({str(month_name).upper()} - NĂM HỌC {school_year})"
    c1.font = Font(name='Arial', size=13, bold=True, color='1A1A1A')
    c1.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 35

    ws.merge_cells('A2:M2')
    c2 = ws['A2']
    c2.value = "Tiêu chí đánh giá: TC1 (Nhận biết) | TC2 (Bày tỏ) | TC3 (Kiềm chế) | TC4 (Đồng cảm) | TC5 (Thích ứng) | TC6 (Lắng nghe) --- Thang đo: Mức 1 (1đ) - Mức 4 (4đ)"
    c2.font = Font(name='Arial', size=9.5, italic=True, color='555555')
    c2.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[2].height = 20

    if df is not None and not df.empty:
        s_col_n = "student" if "student" in df.columns else ("Tên học sinh" if "Tên học sinh" in df.columns else None)
        total_stds = df[s_col_n].apply(clean_key).nunique() if s_col_n else len(df)
    else:
        total_stds = 0

    ws.merge_cells('A3:M3')
    c3 = ws['A3']
    c3.value = f"Lớp: {class_name}   |   Tổng số học sinh: {total_stds}   |   Giáo viên lớp: {teacher_name}   |   Cơ sở: {campus_name}   |   Ngày xuất: {datetime.today().strftime('%d/%m/%Y')}"
    c3.font = Font(name='Arial', size=10, bold=True, color='2D2D2D')
    c3.alignment = Alignment(horizontal='left', vertical='center')
    ws.row_dimensions[3].height = 25

    cols = [
        "STT", "Tên học sinh", "TC1", "TC2", "TC3", "TC4", "TC5", "TC6",
        "Điểm TB (PEQ)", "Nhóm Trạng Thái", "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)",
        "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
    ]
    for col_idx, col_name in enumerate(cols, start=1):
        cell = ws.cell(row=4, column=col_idx, value=col_name)
        cell.font = Font(name='Arial', size=10, bold=True, color='1A1A1A')
        cell.fill = PatternFill(start_color=tfa_yellow, end_color=tfa_yellow, fill_type='solid')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = border_header
    ws.row_dimensions[4].height = 30

    row_cursor = 5
    if df is not None and not df.empty:
        for stt, (_, r) in enumerate(df.iterrows(), start=1):
            s_name = str(r.get("student", r.get("Tên học sinh", "")))
            tc1 = pd.to_numeric(r.get("tc1", r.get("TC1", 0)), errors='coerce') or 0
            tc2 = pd.to_numeric(r.get("tc2", r.get("TC2", 0)), errors='coerce') or 0
            tc3 = pd.to_numeric(r.get("tc3", r.get("TC3", 0)), errors='coerce') or 0
            tc4 = pd.to_numeric(r.get("tc4", r.get("TC4", 0)), errors='coerce') or 0
            tc5 = pd.to_numeric(r.get("tc5", r.get("TC5", 0)), errors='coerce') or 0
            tc6 = pd.to_numeric(r.get("tc6", r.get("TC6", 0)), errors='coerce') or 0
            peq = round((tc1 + tc2 + tc3 + tc4 + tc5 + tc6) / 6.0, 2)
            grp = "DUY TRÌ" if peq >= 3.2 else ("CẦN CẢI THIỆN" if peq >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")
            ctx = str(r.get("context", r.get("Bối cảnh/Minh chứng điển hình (hành vi cụ thể)", "")))
            cnc = str(r.get("conclusion", r.get("Kết luận xu hướng", "")))
            pln = str(r.get("plan", r.get("Kế hoạch tác động tiếp theo", "")))

            row_vals = [stt, s_name, tc1, tc2, tc3, tc4, tc5, tc6, peq, grp, ctx, cnc, pln]
            for col_idx, val in enumerate(row_vals, start=1):
                cell = ws.cell(row=row_cursor, column=col_idx, value=val)
                cell.font = Font(name='Arial', size=9.5)
                cell.border = border_thin
                if col_idx == 1:
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                elif col_idx == 2:
                    cell.font = Font(name='Arial', size=9.5, bold=True)
                    cell.alignment = Alignment(horizontal='left', vertical='center')
                elif 3 <= col_idx <= 9:
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    if col_idx == 9: cell.font = Font(name='Arial', size=9.5, bold=True)
                elif col_idx == 10:
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    if grp == "DUY TRÌ":
                        cell.fill = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="1B5E20")
                    elif grp == "CẦN CẢI THIỆN":
                        cell.fill = PatternFill(start_color="FFE082", end_color="FFE082", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="E65100")
                    else:
                        cell.fill = PatternFill(start_color="FFCDD2", end_color="FFCDD2", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="B71C1C")
                else:
                    cell.alignment = Alignment(horizontal='left', vertical='top', wrap_text=True)
            ws.row_dimensions[row_cursor].height = 45
            row_cursor += 1

    row_cursor += 1
    ws.merge_cells(start_row=row_cursor, start_column=1, end_row=row_cursor, end_column=13)
    foot_title = ws.cell(row=row_cursor, column=1, value="* Thông tin mô tả về công thức tính & phân loại:")
    foot_title.font = Font(name='Arial', size=9.5, bold=True, color='2D2D2D')
    row_cursor += 1
    notes = [
        "1. P_EQ (Điểm trung bình EQ) = (TC1 + TC2 + TC3 + TC4 + TC5 + TC6) / 6 (Lấy chuẩn 2 chữ số thập phân).",
        "2. Nhóm DUY TRÌ (3.2 <= P_EQ <= 4.0): Trẻ làm chủ tốt cảm xúc, ổn định, tích cực hòa đồng. Tiếp tục duy trì và bồi dưỡng năng lực dẫn dắt.",
        "3. Nhóm CẦN CẢI THIỆN (2.0 <= P_EQ < 3.2): Trẻ có biểu hiện bộc phát ở một số tình huống. Cần hỗ trợ gọi tên cảm xúc và thực hành Góc bình tĩnh.",
        "4. Nhóm HỖ TRỢ ĐẶC BIỆT (P_EQ < 2.0): Trẻ gặp khó khăn lớn trong việc kiềm chế và hòa nhập. Giáo viên cần đồng hành 1-1 và phối hợp chặt chẽ cùng gia đình."
    ]
    for n in notes:
        ws.merge_cells(start_row=row_cursor, start_column=1, end_row=row_cursor, end_column=13)
        fn = ws.cell(row=row_cursor, column=1, value=n)
        fn.font = Font(name='Arial', size=8.5, italic=True, color='555555')
        row_cursor += 1

    col_widths = {1: 6, 2: 24, 3: 8, 4: 8, 5: 8, 6: 8, 7: 8, 8: 8, 9: 14, 10: 18, 11: 45, 12: 35, 13: 35}
    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    wb.save(output)
    return output.getvalue()

def create_styled_yearly_pivot_xlsx(df_pivot, month_cols, class_name, teacher_name, campus_name, school_year):
    """ Tạo file Excel Bảng Tổng Hợp So Sánh EQ Cả Năm theo từng cột tháng (1 dòng / 1 học sinh) """
    import io
    output = io.BytesIO()
    if not OPENPYXL_AVAILABLE:
        return df_pivot.to_csv(index=False).encode('utf-8-sig')
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tong_Hop_EQ_Ca_Nam"
    ws.views.sheetView[0].showGridLines = True

    tfa_yellow = "FFC107"
    border_thin = Border(
        left=Side(style='thin', color='D3D3D3'), right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'), bottom=Side(style='thin', color='D3D3D3')
    )
    border_header = Border(
        left=Side(style='thin', color='BDBDBD'), right=Side(style='thin', color='BDBDBD'),
        top=Side(style='medium', color='BDBDBD'), bottom=Side(style='medium', color='BDBDBD')
    )

    cols = list(df_pivot.columns)
    num_cols = max(len(cols), 6)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=num_cols)
    c1 = ws.cell(row=1, column=1, value=f"BẢNG TỔNG HỢP & SO SÁNH TIẾN TRÌNH EQ CẢ NĂM THEO THÁNG (NĂM HỌC {school_year})")
    c1.font = Font(name='Arial', size=13, bold=True, color='1A1A1A')
    c1.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 32

    total_stds = len(df_pivot) if df_pivot is not None else 0
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=num_cols)
    c2 = ws.cell(row=2, column=1, value=f"Lớp: {class_name}   |   Tổng số học sinh: {total_stds}   |   Giáo viên lớp: {teacher_name}   |   Cơ sở: {campus_name}   |   Ngày xuất: {datetime.today().strftime('%d/%m/%Y')}")
    c2.font = Font(name='Arial', size=10, bold=True, color='2D2D2D')
    c2.alignment = Alignment(horizontal='left', vertical='center')
    ws.row_dimensions[2].height = 24

    for col_idx, col_name in enumerate(cols, start=1):
        cell = ws.cell(row=3, column=col_idx, value=col_name)
        cell.font = Font(name='Arial', size=10, bold=True, color='1A1A1A')
        cell.fill = PatternFill(start_color=tfa_yellow, end_color=tfa_yellow, fill_type='solid')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = border_header
    ws.row_dimensions[3].height = 28

    row_cursor = 4
    if df_pivot is not None and not df_pivot.empty:
        for _, r in df_pivot.iterrows():
            for col_idx, col_name in enumerate(cols, start=1):
                val = r[col_name]
                cell = ws.cell(row=row_cursor, column=col_idx, value=val)
                cell.font = Font(name='Arial', size=9.5)
                cell.border = border_thin
                if col_name == "STT":
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                elif col_name == "Tên học sinh":
                    cell.font = Font(name='Arial', size=9.5, bold=True)
                    cell.alignment = Alignment(horizontal='left', vertical='center')
                elif col_name in month_cols or col_name == "Điểm mới nhất":
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    try:
                        num_v = float(val)
                        cell.value = round(num_v, 2)
                        if num_v >= 3.2:
                            cell.fill = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")
                            cell.font = Font(name='Arial', size=9.5, bold=True, color="1B5E20")
                        elif num_v >= 2.0:
                            cell.fill = PatternFill(start_color="FFF8E1", end_color="FFF8E1", fill_type="solid")
                            cell.font = Font(name='Arial', size=9.5, color="E65100")
                        elif num_v > 0:
                            cell.fill = PatternFill(start_color="FFCDD2", end_color="FFCDD2", fill_type="solid")
                            cell.font = Font(name='Arial', size=9.5, bold=True, color="B71C1C")
                    except Exception:
                        pass
                elif col_name == "Biến thiên":
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    s_v = str(val)
                    if s_v.startswith("+") and s_v != "+0.00":
                        cell.font = Font(name='Arial', size=9.5, bold=True, color="1B5E20")
                    elif s_v.startswith("-"):
                        cell.font = Font(name='Arial', size=9.5, bold=True, color="B71C1C")
                elif col_name == "Trạng thái mới nhất":
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    grp = str(val)
                    if "DUY TRÌ" in grp:
                        cell.fill = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="1B5E20")
                    elif "CẦN CẢI THIỆN" in grp:
                        cell.fill = PatternFill(start_color="FFE082", end_color="FFE082", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="E65100")
                    elif "HỖ TRỢ ĐẶC BIỆT" in grp:
                        cell.fill = PatternFill(start_color="FFCDD2", end_color="FFCDD2", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="B71C1C")
                else:
                    cell.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
            ws.row_dimensions[row_cursor].height = 24
            row_cursor += 1

    for col_idx, col_name in enumerate(cols, start=1):
        if col_name == "STT": w = 6
        elif col_name == "Tên học sinh": w = 26
        elif col_name in month_cols: w = 13
        elif col_name in ["Điểm mới nhất", "Biến thiên"]: w = 15
        elif col_name == "Trạng thái mới nhất": w = 22
        else: w = 18
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    wb.save(output)
    return output.getvalue()

def create_styled_comparisons_xlsx(df, class_name, teacher_name, campus_name, school_year, period_1_label, period_2_label):
    """ Tạo file Excel Bảng Xu Hướng & So Sánh EQ chuẩn màu sắc TFA, biến thiên và bảng thống kê lớp """
    import io
    output = io.BytesIO()
    if not OPENPYXL_AVAILABLE:
        return df.to_csv(index=False).encode('utf-8-sig')
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Xu_Huong_EQ_Lop"
    ws.views.sheetView[0].showGridLines = True

    tfa_yellow = "FFC107"
    border_thin = Border(
        left=Side(style='thin', color='D3D3D3'), right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'), bottom=Side(style='thin', color='D3D3D3')
    )
    border_header = Border(
        left=Side(style='thin', color='BDBDBD'), right=Side(style='thin', color='BDBDBD'),
        top=Side(style='medium', color='BDBDBD'), bottom=Side(style='medium', color='BDBDBD')
    )

    ws.merge_cells('A1:H1')
    c1 = ws['A1']
    c1.value = "BẢNG XU HƯỚNG PHÁT TRIỂN EQ CỦA TRẺ"
    c1.font = Font(name='Arial', size=13, bold=True, color='1A1A1A')
    c1.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 30

    ws.merge_cells('A2:H2')
    c2 = ws['A2']
    c2.value = f"(Bảng này so sánh kết quả giữa {period_1_label} và {period_2_label} để đưa ra nhận định về sự tiến bộ)"
    c2.font = Font(name='Arial', size=9.5, italic=True, color='555555')
    c2.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[2].height = 20

    if df is not None and not df.empty:
        s_col_n = "student" if "student" in df.columns else ("Tên học sinh" if "Tên học sinh" in df.columns else None)
        total_stds = df[s_col_n].apply(clean_key).nunique() if s_col_n else len(df)
    else:
        total_stds = 0

    ws.merge_cells('A3:H3')
    c3 = ws['A3']
    c3.value = f"Lớp: {class_name}   |   Tổng số học sinh: {total_stds}   |   Giáo viên lớp: {teacher_name}   |   Cơ sở: {campus_name}   |   Năm học: {school_year}"
    c3.font = Font(name='Arial', size=10, bold=True, color='2D2D2D')
    c3.alignment = Alignment(horizontal='left', vertical='center')
    ws.row_dimensions[3].height = 25

    cols = [
        "STT", "Tên học sinh", f"Điểm {period_1_label}", f"Điểm {period_2_label}",
        "Biến thiên", "Xu hướng EQ", "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
    ]
    for col_idx, col_name in enumerate(cols, start=1):
        cell = ws.cell(row=4, column=col_idx, value=col_name)
        cell.font = Font(name='Arial', size=10, bold=True, color='1A1A1A')
        cell.fill = PatternFill(start_color=tfa_yellow, end_color=tfa_yellow, fill_type='solid')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = border_header
    ws.row_dimensions[4].height = 30

    row_cursor = 5
    s1_vals, s2_vals = [], []
    if df is not None and not df.empty:
        for stt, (_, r) in enumerate(df.iterrows(), start=1):
            s_name = str(r.get("student", r.get("Tên học sinh", "")))
            s1 = float(pd.to_numeric(r.get("score_term1", r.get("Điểm đợt 1", r.get(f"Điểm {period_1_label}", 0))), errors='coerce') or 0.0)
            s2 = float(pd.to_numeric(r.get("score_term2", r.get("Điểm đợt 2", r.get(f"Điểm {period_2_label}", 0))), errors='coerce') or 0.0)
            delta = round(s2 - s1, 2)
            if delta >= 0.5: trend = "TIẾN BỘ VƯỢT BẬC"
            elif delta > 0: trend = "TIẾN BỘ"
            elif delta == 0: trend = "DUY TRÌ ỔN ĐỊNH"
            else: trend = "CẦN LƯU Ý (THỤT LÙI)"
            cnc = str(r.get("conclusion", r.get("Kết luận xu hướng", "")))
            pln = str(r.get("plan", r.get("Kế hoạch tác động tiếp theo", "")))

            s1_vals.append(s1)
            s2_vals.append(s2)

            row_vals = [stt, s_name, s1, s2, f"{delta:+.2f}", trend, cnc, pln]
            for col_idx, val in enumerate(row_vals, start=1):
                cell = ws.cell(row=row_cursor, column=col_idx, value=val)
                cell.font = Font(name='Arial', size=9.5)
                cell.border = border_thin
                if col_idx == 1: cell.alignment = Alignment(horizontal='center', vertical='center')
                elif col_idx == 2:
                    cell.font = Font(name='Arial', size=9.5, bold=True)
                    cell.alignment = Alignment(horizontal='left', vertical='center')
                elif 3 <= col_idx <= 5:
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    if col_idx == 5: cell.font = Font(name='Arial', size=9.5, bold=True)
                elif col_idx == 6:
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    if "VƯỢT BẬC" in trend or trend == "TIẾN BỘ":
                        cell.fill = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="1B5E20")
                    elif "DUY TRÌ" in trend:
                        cell.fill = PatternFill(start_color="E0F7FA", end_color="E0F7FA", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="006064")
                    else:
                        cell.fill = PatternFill(start_color="FFCDD2", end_color="FFCDD2", fill_type="solid")
                        cell.font = Font(name='Arial', size=9, bold=True, color="B71C1C")
                else:
                    cell.alignment = Alignment(horizontal='left', vertical='top', wrap_text=True)
            ws.row_dimensions[row_cursor].height = 40
            row_cursor += 1

    row_cursor += 1
    ws.merge_cells(start_row=row_cursor, start_column=1, end_row=row_cursor, end_column=8)
    head_stats = ws.cell(row=row_cursor, column=1, value="📊 THÔNG TIN PHÂN TÍCH TỔNG HỢP TOÀN LỚP (GIỮA 2 ĐỢT SO SÁNH)")
    head_stats.font = Font(name='Arial', size=10, bold=True, color='1A1A1A')
    row_cursor += 1

    tot = len(s1_vals) if s1_vals else 1
    dt_1 = sum(1 for v in s1_vals if v >= 3.2) / tot * 100
    dt_2 = sum(1 for v in s2_vals if v >= 3.2) / tot * 100
    ct_1 = sum(1 for v in s1_vals if 2.0 <= v < 3.2) / tot * 100
    ct_2 = sum(1 for v in s2_vals if 2.0 <= v < 3.2) / tot * 100
    ht_1 = sum(1 for v in s1_vals if v < 2.0) / tot * 100
    ht_2 = sum(1 for v in s2_vals if v < 2.0) / tot * 100

    stats_data = [
        ("Tỉ lệ nhóm DUY TRÌ (PEQ >= 3.2)", f"{dt_1:.1f}%", f"{dt_2:.1f}%", f"{dt_2 - dt_1:+.1f}%"),
        ("Tỉ lệ nhóm CẦN CẢI THIỆN (2.0 <= PEQ < 3.2)", f"{ct_1:.1f}%", f"{ct_2:.1f}%", f"{ct_2 - ct_1:+.1f}%"),
        ("Tỉ lệ nhóm HỖ TRỢ ĐẶC BIỆT (PEQ < 2.0)", f"{ht_1:.1f}%", f"{ht_2:.1f}%", f"{ht_2 - ht_1:+.1f}%")
    ]
    stat_header = ["Chỉ số thống kê toàn lớp", period_1_label, period_2_label, "Thay đổi (%)"]
    for sc_idx, sc_title in enumerate(stat_header, start=1):
        cell = ws.cell(row=row_cursor, column=sc_idx, value=sc_title)
        cell.font = Font(name='Arial', size=9.5, bold=True, color='1A1A1A')
        cell.fill = PatternFill(start_color="FFF3E0", end_color="FFF3E0", fill_type="solid")
        cell.border = border_thin
    row_cursor += 1
    for row_s in stats_data:
        for sc_idx, sc_val in enumerate(row_s, start=1):
            cell = ws.cell(row=row_cursor, column=sc_idx, value=sc_val)
            cell.font = Font(name='Arial', size=9)
            cell.border = border_thin
            if sc_idx > 1: cell.alignment = Alignment(horizontal='center', vertical='center')
        row_cursor += 1

    col_widths = {1: 6, 2: 24, 3: 16, 4: 16, 5: 14, 6: 22, 7: 40, 8: 40}
    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    wb.save(output)
    return output.getvalue()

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
        logo_p = find_logo_path()
        if logo_p and os.path.exists(logo_p):
            st.image(logo_p, width=220)
        else:
            st.markdown("<h3 style='color: #FF9800; font-weight: 800; margin-bottom: 10px;'>☀️ THE FIRST ACADEMY</h3>", unsafe_allow_html=True)

        with st.form(key="login_form"):
            st.markdown("""
                <div style="text-align: center; margin-bottom: 15px;">
                    <h3 style="color: #1A1A1A; margin: 0; font-weight: 700;">🔐 ĐĂNG NHẬP HỆ THỐNG</h3>
                    <p style="color: #666; font-size: 13px; margin: 5px 0 0 0;">Dành cho Ban Giám Hiệu & Giáo Viên TFA</p>
                </div>
            """, unsafe_allow_html=True)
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
                <span class="campus-badge">🏢 TFA Him Lam (Phường Tân Hưng, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Dương Bạch Mai (Phường Chánh Hưng, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Lê Văn Sỹ (Phường Phú Nhuận, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Trần Thị Lý (Phường Hòa Cường, TP.Đà Nẵng)</span>
            </div>
        """, unsafe_allow_html=True)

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
            
            st.markdown("##### 🔍 Bộ Lọc Dữ Liệu Báo Cáo Chuyên Sâu 6 Cấp (Toàn Trường)")
            c1, c2, c3 = st.columns(3)
            with c1: sa_sel_campus = st.selectbox("1. Chọn Cơ sở:", ["Tất cả cơ sở"] + list(CAMPUS_MAP.values()), key="sa_eval_campus")
            with c2: sa_sel_class = st.selectbox("2. Chọn Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="sa_eval_class")
            with c3: sa_sel_year = st.selectbox("3. Chọn Năm Học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="sa_eval_year")
            
            c4, c5, c6 = st.columns(3)
            with c4: sa_sel_term = st.selectbox("4. Mốc Thời Gian (Tháng/Quý):", ["Tất cả kỳ/tháng"] + [f"Tháng {m}" for m in range(1, 13)] + ["Quý 1", "Quý 2", "Quý 3", "Quý 4"], key="sa_eval_term")
            
            u_df = st.session_state.users_df
            teacher_list = ["Tất cả giáo viên"]
            if not u_df.empty:
                t_mask = u_df["role"].apply(clean_key) == "teacher"
                if sa_sel_campus != "Tất cả cơ sở":
                    t_mask = t_mask & u_df["campus"].apply(lambda v: is_campus_match(v, "", sa_sel_campus))
                if sa_sel_class != "Tất cả các lớp":
                    t_mask = t_mask & u_df["class_name"].apply(lambda v: is_class_match(v, sa_sel_class))
                teacher_list += sorted(list(set(u_df[t_mask]["name"].dropna().tolist())))
            with c5: sa_sel_teacher = st.selectbox("5. Chọn Giáo Viên:", teacher_list, key="sa_eval_teacher")
            
            s_df = st.session_state.students_df
            student_list = ["Tất cả học sinh"]
            if not s_df.empty:
                if sa_sel_teacher != "Tất cả giáo viên":
                    s_df = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, sa_sel_teacher, sa_sel_teacher))]
                student_list += sorted(list(set(s_df["student_name"].dropna().tolist())))
            with c6: sa_sel_student = st.selectbox("6. Chọn Học Sinh:", student_list, key="sa_eval_student")
            
            st.markdown("---")
            st.markdown("#### 1. Báo Cáo Đánh Giá EQ Chuẩn 6 Tiêu Chí (Bảng Đã Lưu)")
            df_eval_raw = st.session_state.evaluations_df
            df_eval_filtered = filter_records_multilevel(
                df_eval_raw, campus_name=sa_sel_campus, class_type=sa_sel_class,
                school_year=sa_sel_year, term_val=sa_sel_term,
                teacher_name=sa_sel_teacher, student_name=sa_sel_student
            )
            df_export = format_evaluations_export(df_eval_filtered)
            st.dataframe(df_export, use_container_width=True)
            
            if not df_eval_filtered.empty:
                render_eq_charts(df_eval_filtered, "(Toàn Trường)")
            else:
                st.info("ℹ️ Chưa có đánh giá EQ 6 Tiêu chí nào được lưu phù hợp với bộ lọc đã chọn.")
                
            st.download_button(
                "📥 Xuất File CSV/Excel Bảng Đánh Giá EQ (Theo Bộ Lọc)",
                df_export.to_csv(index=False).encode('utf-8-sig'),
                f"Bao_Cao_Tong_Hop_EQ_TFA_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv",
                key="sa_eval_download_btn"
            )
            
            st.markdown("---")
            st.markdown("#### ⚡ 2. TỰ ĐỘNG TỔNG HỢP & XUẤT BÁO CÁO EQ TỪ NHẬT KÝ HẰNG NGÀY (DAILY LOGS)")
            st.caption("👉 Giúp BGH & Admin chủ động rút báo cáo tổng hợp EQ lập tức từ dữ liệu theo dõi ngày do giáo viên nhập mà không cần chờ giáo viên tự làm bài đánh giá tháng.")
            
            df_daily_raw = st.session_state.daily_logs_df
            if not df_daily_raw.empty:
                df_synth = synthesize_daily_logs_report(
                    df_daily_raw, campus_name=sa_sel_campus, class_type=sa_sel_class,
                    school_year=sa_sel_year, term_val=sa_sel_term,
                    teacher_name=sa_sel_teacher, student_name=sa_sel_student
                )
                if not df_synth.empty:
                    st.dataframe(df_synth, use_container_width=True)
                    st.download_button(
                        "📥 Tải Báo Cáo EQ Tự Động Từ Nhật Ký Ngày (.csv)",
                        df_synth.to_csv(index=False).encode('utf-8-sig'),
                        f"Bao_Cao_EQ_Tu_Dong_Tu_Nhat_Ky_Ngay_TFA_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv",
                        key="sa_dl_download_btn"
                    )
                else:
                    st.info("ℹ️ Không đủ dữ liệu Nhật ký ngày để tự động tổng hợp báo cáo cho học sinh đã chọn.")
            else:
                st.info("ℹ️ Chưa ghi nhận Nhật ký cảm xúc hằng ngày nào phù hợp với bộ lọc đã chọn.")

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
            
            st.markdown("##### 🔍 Bộ Lọc Dữ Liệu Báo Cáo Cơ Sở (Phân Cấp Động)")
            col_ca1, col_ca2, col_ca3 = st.columns(3)
            with col_ca1: ca_sel_class = st.selectbox("1. Chọn Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="ca_eval_class")
            with col_ca2: ca_sel_year = st.selectbox("2. Chọn Năm Học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="ca_eval_year")
            with col_ca3: ca_sel_term = st.selectbox("3. Mốc Thời Gian (Tháng/Quý):", ["Tất cả kỳ/tháng"] + [f"Tháng {m}" for m in range(1, 13)] + ["Quý 1", "Quý 2", "Quý 3", "Quý 4"], key="ca_eval_term")
            
            col_ca4, col_ca5 = st.columns(2)
            u_df = st.session_state.users_df
            teacher_list = ["Tất cả giáo viên"]
            if not u_df.empty:
                t_mask = (u_df["role"].apply(clean_key) == "teacher") & (u_df["campus_code"].apply(clean_key) == clean_key(my_code))
                if ca_sel_class != "Tất cả các lớp":
                    t_mask = t_mask & u_df["class_name"].apply(lambda v: is_class_match(v, ca_sel_class))
                teacher_list += sorted(list(set(u_df[t_mask]["name"].dropna().tolist())))
            with col_ca4: ca_sel_teacher = st.selectbox("4. Chọn Giáo Viên:", teacher_list, key="ca_eval_teacher")
            
            s_df = st.session_state.students_df
            student_list = ["Tất cả học sinh"]
            if not s_df.empty:
                if ca_sel_teacher != "Tất cả giáo viên":
                    s_df = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, ca_sel_teacher, ca_sel_teacher))]
                student_list += sorted(list(set(s_df["student_name"].dropna().tolist())))
            with col_ca5: ca_sel_student = st.selectbox("5. Chọn Học Sinh:", student_list, key="ca_eval_student")
            
            st.markdown("---")
            st.markdown("#### 1. Báo Cáo Đánh Giá EQ 6 Tiêu Chí Cơ Sở (Bảng Đã Lưu)")
            df_eval_raw = st.session_state.evaluations_df
            df_eval_filtered = filter_records_multilevel(
                df_eval_raw, campus_code=my_code, campus_name=my_campus,
                class_type=ca_sel_class, school_year=ca_sel_year,
                term_val=ca_sel_term, teacher_name=ca_sel_teacher, student_name=ca_sel_student
            )
            df_export = format_evaluations_export(df_eval_filtered)
            st.dataframe(df_export, use_container_width=True)
            
            st.download_button(
                "📥 Xuất File CSV/Excel Báo Cáo EQ Cơ Sở (Theo Bộ Lọc)",
                df_export.to_csv(index=False).encode('utf-8-sig'),
                f"Bao_Cao_EQ_{my_code}_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv",
                key="ca_eval_download_btn"
            )
            
            st.markdown("---")
            st.markdown("#### ⚡ 2. TỰ ĐỘNG TỔNG HỢP & XUẤT BÁO CÁO EQ TỪ NHẬT KÝ HẰNG NGÀY (DAILY LOGS)")
            st.caption("👉 Giúp BGH chủ động rút báo cáo tổng hợp EQ lập tức từ dữ liệu theo dõi ngày do giáo viên nhập mà không cần chờ giáo viên tự làm bài đánh giá tháng.")
            
            df_daily_raw = st.session_state.daily_logs_df
            if not df_daily_raw.empty:
                df_synth = synthesize_daily_logs_report(
                    df_daily_raw, campus_name=my_campus, class_type=ca_sel_class,
                    school_year=ca_sel_year, term_val=ca_sel_term,
                    teacher_name=ca_sel_teacher, student_name=ca_sel_student
                )
                if not df_synth.empty:
                    st.dataframe(df_synth, use_container_width=True)
                    st.download_button(
                        f"📥 Tải Báo Cáo EQ Tự Động Từ Nhật Ký Ngày Cơ Sở {my_code} (.csv)",
                        df_synth.to_csv(index=False).encode('utf-8-sig'),
                        f"Bao_Cao_EQ_Tu_Dong_DailyLogs_{my_code}_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv",
                        key="ca_dl_download_btn"
                    )
                else:
                    st.info("ℹ️ Không đủ dữ liệu Nhật ký ngày để tự động tổng hợp báo cáo cho học sinh đã chọn.")
            else:
                st.info("ℹ️ Chưa ghi nhận Nhật ký cảm xúc hằng ngày nào phù hợp với bộ lọc đã chọn.")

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
                        st.session_state.daily_logs_df["_d"] = st.session_state.daily_logs_df[d_d_col].astype(str).str.strip()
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
                st.warning("⚠️ Lớp bạn chưa có học sinh. Vui lòng thêm học sinh ở Mục 1!")
            else:
                std_options = ["Tất cả học sinh / Cả lớp"] + raw_stds
                col_e1, col_e2, col_e3, col_e4 = st.columns([1.5, 1.2, 1.2, 1.2])
                with col_e1: std_eval = st.selectbox("Chọn học sinh / Cả lớp:", std_options)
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

                # TRƯỜNG HỢP 1: XEM & XUẤT BẢNG ĐÁNH GIÁ CHO CẢ LỚP
                if std_eval == "Tất cả học sinh / Cả lớp":
                    st.markdown(f"#### 📋 BẢNG KẾT QUẢ ĐÁNH GIÁ EQ 6 TIÊU CHÍ TOÀN LỚP ({eval_month.upper()} - {eval_school_year})")
                    e_df = st.session_state.evaluations_df
                    class_eval_rows = []
                    for s_name in raw_stds:
                        existing_rec = None
                        if not e_df.empty:
                            e_t_c = "teacher" if "teacher" in e_df.columns else "Teacher"
                            e_s_c = "student" if "student" in e_df.columns else "Student"
                            e_y_c = "school_year" if "school_year" in e_df.columns else "School_Year"
                            e_tm_c = "term" if "term" in e_df.columns else "Term"
                            m = (
                                (e_df[e_t_c].apply(lambda v: is_teacher_match(v, user_key, user_info['name']))) &
                                (e_df[e_s_c].apply(clean_key) == clean_key(s_name)) &
                                (e_df[e_y_c].apply(clean_key) == clean_key(eval_school_year)) &
                                (e_df[e_tm_c].apply(is_term_match, target_term=eval_month))
                            )
                            if m.any():
                                existing_rec = e_df[m].iloc[-1]

                        if existing_rec is not None:
                            class_eval_rows.append({
                                "student": s_name,
                                "tc1": existing_rec.get("tc1", 0), "tc2": existing_rec.get("tc2", 0),
                                "tc3": existing_rec.get("tc3", 0), "tc4": existing_rec.get("tc4", 0),
                                "tc5": existing_rec.get("tc5", 0), "tc6": existing_rec.get("tc6", 0),
                                "p_eq": existing_rec.get("p_eq", 0), "group_clean": existing_rec.get("group_clean", "CẦN CẢI THIỆN"),
                                "context": existing_rec.get("context", ""), "conclusion": existing_rec.get("conclusion", ""),
                                "plan": existing_rec.get("plan", ""), "eval_date": existing_rec.get("eval_date", eval_date_str)
                            })
                        else:
                            mapped = auto_map_daily_to_criteria(s_name, user_info['name'], st.session_state.daily_logs_df, eval_month, eval_school_year, user_key)
                            if mapped:
                                class_eval_rows.append({
                                    "student": s_name,
                                    "tc1": mapped["TC1"], "tc2": mapped["TC2"], "tc3": mapped["TC3"],
                                    "tc4": mapped["TC4"], "tc5": mapped["TC5"], "tc6": mapped["TC6"],
                                    "p_eq": mapped["P_EQ"], "group_clean": mapped["Group_Clean"],
                                    "context": mapped["Context"], "conclusion": mapped["Conclusion"],
                                    "plan": mapped["Plan"], "eval_date": eval_date_str
                                })
                            else:
                                class_eval_rows.append({
                                    "student": s_name,
                                    "tc1": 0, "tc2": 0, "tc3": 0, "tc4": 0, "tc5": 0, "tc6": 0,
                                    "p_eq": 0.0, "group_clean": "CHƯA ĐÁNH GIÁ",
                                    "context": "Chưa có dữ liệu nhật ký", "conclusion": "Chưa đánh giá",
                                    "plan": "Cần theo dõi thêm", "eval_date": eval_date_str
                                })

                    df_class_eval = pd.DataFrame(class_eval_rows)
                    df_class_export = format_evaluations_export(df_class_eval)
                    st.dataframe(df_class_export, use_container_width=True)

                    col_cls_x, col_cls_c = st.columns(2)
                    with col_cls_x:
                        xlsx_cls = create_styled_evaluations_xlsx(
                            df_class_export, user_info.get('class_name', curr_age_group),
                            user_info['name'], user_info['campus'], eval_month, eval_school_year
                        )
                        st.download_button(
                            "📥 Xuất Bảng Đánh Giá EQ Cả Lớp (.xlsx - Chuẩn Mẫu Có Màu)",
                            xlsx_cls,
                            f"Bang_Danh_Gia_EQ_Lop_{eval_month}_{eval_school_year.replace(' ', '')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                    with col_cls_c:
                        st.download_button(
                            "📄 Xuất Bảng Đánh Giá EQ Cả Lớp (.csv)",
                            df_class_export.to_csv(index=False).encode('utf-8-sig'),
                            f"Bang_Danh_Gia_EQ_Lop_{eval_month}_{eval_school_year.replace(' ', '')}.csv",
                            "text/csv"
                        )

                # TRƯỜNG HỢP 2: ĐÁNH GIÁ CHO TỪNG HỌC SINH RIÊNG BIỆT
                else:
                    e_df = st.session_state.evaluations_df
                    saved_rec = None
                    if not e_df.empty:
                        e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
                        e_s_col = "student" if "student" in e_df.columns else "Student"
                        e_term_col = "term" if "term" in e_df.columns else "Term"
                        e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
                        m_saved = (
                            (e_df[e_t_col].apply(lambda v: is_teacher_match(v, user_key, user_info['name']))) &
                            (e_df[e_s_col].apply(clean_key) == clean_key(std_eval)) &
                            (e_df[e_y_col].apply(clean_key) == clean_key(eval_school_year)) &
                            (e_df[e_term_col].apply(is_term_match, target_term=eval_month))
                        )
                        if m_saved.any():
                            saved_rec = e_df[m_saved].iloc[-1]

                    if saved_rec is not None:
                        st.success(f"ℹ️ **Đã tìm thấy Bảng Đánh Giá EQ {eval_month} của bé {std_eval}.** Bạn có thể xem lại hoặc chỉnh sửa thông tin bên dưới rồi bấm Lưu!")

                    mapped_res = auto_map_daily_to_criteria(
                        std_eval, user_info['name'], st.session_state.daily_logs_df,
                        eval_month, eval_school_year, user_key
                    )

                    st.markdown("---")
                    st.markdown("### 🤖 1. PHÂN TÍCH & GỢI Ý TỰ ĐỘNG TỪ HỆ THỐNG")
                    st.caption("Dữ liệu được thuật toán tự động quét từ toàn bộ Nhật Ký Cảm Xúc hằng ngày trong tháng của bé để làm căn cứ tham khảo.")

                    if mapped_res:
                        col_g1, col_g2, col_g3 = st.columns([1, 1, 1.2])
                        with col_g1:
                            st.metric("Điểm TB Hệ Thống (P_EQ):", f"{mapped_res['P_EQ']:.2f}")
                        with col_g2:
                            st.metric("Nhóm Trạng Thái Gợi Ý:", mapped_res["Group_Clean"])
                        with col_g3:
                            st.metric("Số ngày nhật ký ghi nhận:", f"{mapped_res['Total_Logs']} ngày")

                        st.markdown(f"**Gợi ý 6 Tiêu chí:** • TC1: Mức {mapped_res['TC1']} | • TC2: Mức {mapped_res['TC2']} | • TC3: Mức {mapped_res['TC3']} | • TC4: Mức {mapped_res['TC4']} | • TC5: Mức {mapped_res['TC5']} | • TC6: Mức {mapped_res['TC6']}")
                        with st.expander("🔍 Xem chi tiết chuỗi minh chứng nhật ký cả tháng của bé", expanded=False):
                            st.text(mapped_res["Context"])

                        col_sys_c1, col_sys_c2 = st.columns(2)
                        with col_sys_c1:
                            st.info(f"💡 **Nhận định xu hướng gợi ý của Hệ thống:**\n\n{mapped_res['Conclusion']}")
                        with col_sys_c2:
                            st.info(f"🎯 **Kế hoạch tác động đề xuất của Hệ thống:**\n\n{mapped_res['Plan']}")

                        if st.button("📋 SAO CHÉP GỢI Ý SANG PHẦN ĐÁNH GIÁ CỦA CÔ"):
                            sess_pfx = f"eval_{std_eval}_{eval_month}_{eval_school_year}"
                            st.session_state[f"{sess_pfx}_tc1"] = mapped_res["TC1"]
                            st.session_state[f"{sess_pfx}_tc2"] = mapped_res["TC2"]
                            st.session_state[f"{sess_pfx}_tc3"] = mapped_res["TC3"]
                            st.session_state[f"{sess_pfx}_tc4"] = mapped_res["TC4"]
                            st.session_state[f"{sess_pfx}_tc5"] = mapped_res["TC5"]
                            st.session_state[f"{sess_pfx}_tc6"] = mapped_res["TC6"]
                            st.session_state[f"{sess_pfx}_ctx"] = mapped_res["Context"]
                            st.session_state[f"{sess_pfx}_cnc"] = mapped_res["Conclusion"]
                            st.session_state[f"{sess_pfx}_pln"] = mapped_res["Plan"]
                            st.success("✅ Đã sao chép toàn bộ gợi ý sang phần đánh giá của Cô bên dưới!")
                            st.rerun()
                    else:
                        st.warning(f"⚠️ Chưa ghi nhận dữ liệu Nhật ký hằng ngày nào của bé **{std_eval}** trong **{eval_month}**. Cô có thể tự đánh giá trực tiếp ở Khối 2 bên dưới!")

                    st.markdown("---")
                    st.markdown("### 👩‍🏫 2. PHIẾU ĐÁNH GIÁ CHÍNH THỨC CỦA GIÁO VIÊN")
                    st.caption("Giáo viên trực tiếp chấm điểm, ghi nhận bối cảnh thực tế và tự định kế hoạch tác động sư phạm cho bé.")

                    sess_pfx = f"eval_{std_eval}_{eval_month}_{eval_school_year}"

                    def get_init_val(k_name, def_v):
                        if saved_rec is not None and k_name in saved_rec and pd.notna(saved_rec[k_name]):
                            return saved_rec[k_name]
                        return st.session_state.get(f"{sess_pfx}_{k_name}", def_v)

                    def_tc1 = int(pd.to_numeric(get_init_val("tc1", mapped_res["TC1"] if mapped_res else 3), errors='coerce') or 3)
                    def_tc2 = int(pd.to_numeric(get_init_val("tc2", mapped_res["TC2"] if mapped_res else 3), errors='coerce') or 3)
                    def_tc3 = int(pd.to_numeric(get_init_val("tc3", mapped_res["TC3"] if mapped_res else 3), errors='coerce') or 3)
                    def_tc4 = int(pd.to_numeric(get_init_val("tc4", mapped_res["TC4"] if mapped_res else 3), errors='coerce') or 3)
                    def_tc5 = int(pd.to_numeric(get_init_val("tc5", mapped_res["TC5"] if mapped_res else 3), errors='coerce') or 3)
                    def_tc6 = int(pd.to_numeric(get_init_val("tc6", mapped_res["TC6"] if mapped_res else 3), errors='coerce') or 3)
                    def_tc1, def_tc2, def_tc3 = max(1, min(4, def_tc1)), max(1, min(4, def_tc2)), max(1, min(4, def_tc3))
                    def_tc4, def_tc5, def_tc6 = max(1, min(4, def_tc4)), max(1, min(4, def_tc5)), max(1, min(4, def_tc6))

                    curr_crit_map = CRITERIA_DATA.get(curr_age_group, CRITERIA_DATA["Kindergarten (4-5 tuổi)"])
                    opts = [1, 2, 3, 4]
                    col_c1, col_c2 = st.columns(2)

                    with col_c1:
                        st.markdown("##### 1. TC1: Nhận biết cảm xúc bản thân")
                        tc1_val = st.radio("Chọn Mức cho TC1:", options=opts, index=def_tc1-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc1_{sess_pfx}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC1'][tc1_val]}")

                        st.markdown("##### 2. TC2: Gọi tên và diễn đạt cảm xúc")
                        tc2_val = st.radio("Chọn Mức cho TC2:", options=opts, index=def_tc2-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc2_{sess_pfx}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC2'][tc2_val]}")

                        st.markdown("##### 3. TC3: Điều chỉnh và kiểm soát cảm xúc")
                        tc3_val = st.radio("Chọn Mức cho TC3:", options=opts, index=def_tc3-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc3_{sess_pfx}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC3'][tc3_val]}")

                    with col_c2:
                        st.markdown("##### 4. TC4: Đồng cảm và quan hệ xã hội")
                        tc4_val = st.radio("Chọn Mức cho TC4:", options=opts, index=def_tc4-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc4_{sess_pfx}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC4'][tc4_val]}")

                        st.markdown("##### 5. TC5: Ảnh hưởng môi trường đến cảm xúc")
                        tc5_val = st.radio("Chọn Mức cho TC5:", options=opts, index=def_tc5-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc5_{sess_pfx}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC5'][tc5_val]}")

                        st.markdown("##### 6. TC6: Phản ứng khi cảm xúc được công nhận")
                        tc6_val = st.radio("Chọn Mức cho TC6:", options=opts, index=def_tc6-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc6_{sess_pfx}", horizontal=True)
                        st.info(f"💡 {curr_crit_map['TC6'][tc6_val]}")

                    peq = round((tc1_val + tc2_val + tc3_val + tc4_val + tc5_val + tc6_val) / 6.0, 2)
                    group_clean = "DUY TRÌ" if peq >= 3.2 else ("CẦN CẢI THIỆN" if peq >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")

                    st.write("")
                    col_res1, col_res2 = st.columns(2)
                    with col_res1:
                        st.metric("🏆 ĐIỂM TB CHÍNH THỨC CỦA CÔ (P_EQ):", f"{peq:.2f}")
                    with col_res2:
                        st.metric("🏷️ XẾP NHÓM TRẠNG THÁI CHÍNH THỨC:", group_clean)

                    st.markdown("---")
                    init_ctx = str(get_init_val("context", mapped_res["Context"] if mapped_res else f"Ghi nhận quan sát thực tế của giáo viên về bé {std_eval} trong {eval_month}..."))
                    init_cnc = str(get_init_val("conclusion", mapped_res["Conclusion"] if mapped_res else f"Bé {std_eval} có điểm PEQ = {peq}, xếp vào nhóm {group_clean}."))
                    init_pln = str(get_init_val("plan", mapped_res["Plan"] if mapped_res else f"Kế hoạch: Tiếp tục theo dõi và đồng hành cùng bé..."))

                    context_input = st.text_area(
                        "📝 Bối cảnh / Minh chứng điển hình do Giáo viên đánh giá (Lưu giữ nguyên vẹn ghi nhận của Cô):",
                        value=init_ctx, key=f"inp_ctx_{sess_pfx}", height=120
                    )

                    col_t_cnc, col_t_pln = st.columns(2)
                    with col_t_cnc:
                        conclusion_input = st.text_area(
                            "📌 Kết luận xu hướng phát triển do Giáo viên nhận định:",
                            value=init_cnc, key=f"inp_cnc_{sess_pfx}", height=120
                        )
                    with col_t_pln:
                        plan_input = st.text_area(
                            "🎯 Kế hoạch tác động tiếp theo do Giáo viên tự định:",
                            value=init_pln, key=f"inp_pln_{sess_pfx}", height=120
                        )

                    col_save_btn, col_exp_btn = st.columns([1.5, 1.5])
                    with col_save_btn:
                        if st.button("💾 Lưu Bảng Đánh Giá Chính Thức Lên Google Sheets"):
                            e_df = st.session_state.evaluations_df
                            e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
                            e_s_col = "student" if "student" in e_df.columns else "Student"
                            e_term_col = "term" if "term" in e_df.columns else "Term"
                            e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"

                            existing_mask = (
                                (e_df[e_t_col].apply(lambda v: is_teacher_match(v, user_key, user_info['name']))) &
                                (e_df[e_s_col].apply(clean_key) == clean_key(std_eval)) &
                                (e_df[e_y_col].apply(clean_key) == clean_key(eval_school_year)) &
                                (e_df[e_term_col].apply(is_term_match, target_term=eval_month))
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
                            st.session_state.evaluations_df["_term"] = st.session_state.evaluations_df[e_term_col].apply(clean_key)
                            st.session_state.evaluations_df["_y"] = st.session_state.evaluations_df[e_y_col].apply(clean_key)
                            st.session_state.evaluations_df = st.session_state.evaluations_df.drop_duplicates(subset=["_t", "_s", "_term", "_y"], keep="last").drop(columns=["_t", "_s", "_term", "_y"])

                            if save_sheet_to_gas("Evaluations", st.session_state.evaluations_df):
                                st.success(f"🎉 Đã lưu vĩnh viễn đánh giá EQ chính thức cho bé **{std_eval}**!")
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
                col_cmp1, col_cmp2, col_cmp3 = st.columns(3)

                if "2 Kỳ" in comp_type:
                    period_1_label, period_2_label = "Kỳ 1 (Tháng 9 - 12)", "Kỳ 2 (Tháng 1 - 5)"
                else:
                    month_list = [f"Tháng {m}" for m in range(1, 13)]
                    with col_cmp1: period_1_label = st.selectbox("Đợt 1:", month_list, index=8)
                    with col_cmp2: period_2_label = st.selectbox("Đợt 2:", month_list, index=9)

                def get_eval_score(std_name, period_str):
                    e_df = st.session_state.evaluations_df
                    if not e_df.empty:
                        e_t_c = "teacher" if "teacher" in e_df.columns else "Teacher"
                        e_s_c = "student" if "student" in e_df.columns else "Student"
                        e_y_c = "school_year" if "school_year" in e_df.columns else "School_Year"
                        e_tm_c = "term" if "term" in e_df.columns else "Term"
                        m = (
                            (e_df[e_t_c].apply(lambda v: is_teacher_match(v, user_key, user_info['name']))) &
                            (e_df[e_s_c].apply(clean_key) == clean_key(std_name)) &
                            (e_df[e_y_c].apply(clean_key) == clean_key(comp_school_year)) &
                            (e_df[e_tm_c].apply(is_term_match, target_term=period_str))
                        )
                        if m.any():
                            rec = e_df[m].iloc[-1]
                            return float(pd.to_numeric(rec.get("p_eq", 0), errors='coerce') or 0.0), str(rec.get("conclusion", "")), str(rec.get("plan", ""))
                    return 0.0, "", ""

                if std_comp == "Tất cả học sinh / Cả lớp":
                    st.markdown(f"#### 📊 BẢNG XU HƯỚNG PHÁT TRIỂN EQ CẢ LỚP ({period_1_label.upper()} VS {period_2_label.upper()})")
                    class_comp_rows = []
                    for s_name in raw_stds:
                        sc1, cnc1, pln1 = get_eval_score(s_name, period_1_label)
                        sc2, cnc2, pln2 = get_eval_score(s_name, period_2_label)
                        delta = round(sc2 - sc1, 2)
                        if delta >= 0.5: trend = "TIẾN BỘ VƯỢT BẬC"
                        elif delta > 0: trend = "TIẾN BỘ"
                        elif delta == 0: trend = "DUY TRÌ ỔN ĐỊNH"
                        else: trend = "CẦN LƯU Ý (THỤT LÙI)"
                        cnc = cnc2 if cnc2 else f"Bé {s_name} có xu hướng {trend.lower()} giữa 2 đợt."
                        pln = pln2 if pln2 else f"Tiếp tục kế hoạch đồng hành hỗ trợ bé."
                        class_comp_rows.append({
                            "teacher": user_info['name'], "campus": user_info['campus'],
                            "class": user_info.get('class_name', 'Kindergarten (4-5 tuổi)'), "student": s_name,
                            "school_year": comp_school_year, "comp_type": comp_type,
                            "period_1": period_1_label, "period_2": period_2_label,
                            "score_term1": sc1, "score_term2": sc2,
                            "delta": delta, "trend": trend,
                            "conclusion": cnc, "plan": pln, "comp_date": comp_date_str
                        })
                    df_class_comp = pd.DataFrame(class_comp_rows)
                    df_class_comp_export = format_comparisons_export(df_class_comp)
                    st.dataframe(df_class_comp_export, use_container_width=True)
                    st.markdown("##### 📊 Thống Kê Biến Thiên EQ Toàn Lớp")
                    st.table(calculate_class_stats(df_class_comp))

                    col_save_all, col_exp_all_x, col_exp_all_c = st.columns([1.2, 1.4, 1.4])
                    with col_save_all:
                        if st.button("💾 Lưu Bảng So Sánh Cả Lớp"):
                            st.session_state.comparisons_df = pd.concat([st.session_state.comparisons_df, df_class_comp], ignore_index=True)
                            st.session_state.comparisons_df["_t"] = st.session_state.comparisons_df['teacher'].apply(clean_key)
                            st.session_state.comparisons_df["_s"] = st.session_state.comparisons_df['student'].apply(clean_key)
                            st.session_state.comparisons_df["_p1"] = st.session_state.comparisons_df['period_1'].apply(clean_key)
                            st.session_state.comparisons_df["_p2"] = st.session_state.comparisons_df['period_2'].apply(clean_key)
                            st.session_state.comparisons_df = st.session_state.comparisons_df.drop_duplicates(subset=["_t", "_s", "_p1", "_p2"], keep="last").drop(columns=["_t", "_s", "_p1", "_p2"])
                            if save_sheet_to_gas("Comparisons", st.session_state.comparisons_df):
                                st.success("🎉 Đã lưu vĩnh viễn bảng so sánh cả lớp lên Google Sheets!")
                                st.rerun()
                    with col_exp_all_x:
                        cls_cmp_xlsx = create_styled_comparisons_xlsx(
                            df_class_comp, user_info.get('class_name', 'Kindergarten (4-5 tuổi)'),
                            user_info['name'], user_info['campus'], comp_school_year, period_1_label, period_2_label
                        )
                        st.download_button(
                            "📊 Xuất Bảng Xu Hướng Cả Lớp (.xlsx - Có Màu)",
                            cls_cmp_xlsx,
                            f"Bang_Xu_Huong_EQ_Lop_{comp_school_year.replace(' ', '')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                    with col_exp_all_c:
                        st.download_button(
                            "📄 Xuất Bảng Xu Hướng Cả Lớp (.csv)",
                            df_class_comp_export.to_csv(index=False).encode('utf-8-sig'),
                            f"Bang_Xu_Huong_EQ_Lop_{comp_school_year.replace(' ', '')}.csv",
                            "text/csv"
                        )
                else:
                    auto_s1, auto_c1, auto_p1 = get_eval_score(std_comp, period_1_label)
                    auto_s2, auto_c2, auto_p2 = get_eval_score(std_comp, period_2_label)
                    if auto_s1 > 0 or auto_s2 > 0:
                        st.info(f"💡 Đã tự động kết nối điểm từ Mục 3: **{period_1_label}** = {auto_s1:.2f}đ | **{period_2_label}** = {auto_s2:.2f}đ")

                    with col_cmp1: score_t1 = st.number_input(f"Điểm {period_1_label}:", min_value=0.0, max_value=4.0, value=auto_s1 if auto_s1 > 0 else 2.2, step=0.1)
                    with col_cmp2: score_t2 = st.number_input(f"Điểm {period_2_label}:", min_value=0.0, max_value=4.0, value=auto_s2 if auto_s2 > 0 else 3.0, step=0.1)
                    with col_cmp3:
                        delta_score = round(score_t2 - score_t1, 2)
                        trend_tag = "TIẾN BỘ VƯỢT BẬC" if delta_score >= 0.5 else ("TIẾN BỘ" if delta_score > 0 else ("DUY TRÌ ỔN ĐỊNH" if delta_score == 0 else "CẦN LƯU Ý (THỤT LÙI)"))
                        st.metric("Biến thiên (Delta):", f"{delta_score:+.2f}", delta=trend_tag)

                    c_def = auto_c2 if auto_c2 else f"Bé {std_comp} có xu hướng {trend_tag.lower()} giữa 2 đợt."
                    p_def = auto_p2 if auto_p2 else f"Tiếp tục kế hoạch đồng hành hỗ trợ bé."
                    c_input = st.text_area("Kết luận xu hướng:", value=c_def)
                    p_input = st.text_area("Kế hoạch tác động tiếp theo:", value=p_def)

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
                                (c_df[c_t_col].apply(lambda v: is_teacher_match(v, user_key, user_info['name']))) &
                                (c_df[c_s_col].apply(clean_key) == clean_key(std_comp)) &
                                (c_df[c_type_col].astype(str).str.strip() == str(comp_type).strip()) &
                                (c_df[c_p1_col].apply(clean_key) == clean_key(period_1_label)) &
                                (c_df[c_p2_col].apply(clean_key) == clean_key(period_2_label))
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
                            st.session_state.comparisons_df["_p1"] = st.session_state.comparisons_df[c_p1_col].apply(clean_key)
                            st.session_state.comparisons_df["_p2"] = st.session_state.comparisons_df[c_p2_col].apply(clean_key)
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
                        single_xlsx = create_styled_comparisons_xlsx(
                            single_comp_df, user_info.get('class_name', 'Kindergarten (4-5 tuổi)'),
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

            col_rpt1, col_rpt2 = st.columns(2)
            with col_rpt1:
                rpt_year = st.selectbox("📅 Chọn Năm học:", SCHOOL_YEAR_OPTIONS, index=2, key="gv_rpt_year")
            with col_rpt2:
                rpt_mode_opts = ["Cả năm (So sánh từng cột theo Tháng)"] + [f"Tháng {m}" for m in range(1, 13)]
                rpt_mode = st.selectbox("🗓️ Chọn Kỳ / Tháng xuất báo cáo:", rpt_mode_opts, index=0, key="gv_rpt_mode")

            t_col = "teacher" if "teacher" in st.session_state.evaluations_df.columns else "Teacher"
            df_my_eval_raw = filter_teacher_records(st.session_state.evaluations_df, t_col, user_key, user_info['name'])

            if not df_my_eval_raw.empty:
                y_c = "school_year" if "school_year" in df_my_eval_raw.columns else "School_Year"
                if y_c in df_my_eval_raw.columns:
                    df_my_eval_raw = df_my_eval_raw[df_my_eval_raw[y_c].apply(lambda v: is_year_match(v, rpt_year))].copy()

            def extract_month_num(term_val):
                s = str(term_val).strip()
                m = re.search(r'(?:tháng|thang|t)?\s*(\d{1,2})', s, re.IGNORECASE)
                if m:
                    val_m = int(m.group(1))
                    if 1 <= val_m <= 12:
                        return val_m
                return None

            st.markdown("##### 1. Bảng Đánh Giá EQ 6 Tiêu Chí Của Lớp")

            if rpt_mode == "Cả năm (So sánh từng cột theo Tháng)":
                if df_my_eval_raw.empty:
                    st.info("ℹ️ Chưa có dữ liệu đánh giá EQ trong năm học này.")
                    df_pivot_show = pd.DataFrame(columns=["STT", "Tên học sinh", "Điểm mới nhất", "Biến thiên", "Trạng thái mới nhất"])
                    month_cols_used = []
                else:
                    s_c = "student" if "student" in df_my_eval_raw.columns else "Student"
                    tm_c = "term" if "term" in df_my_eval_raw.columns else "Term"
                    peq_c = "p_eq" if "p_eq" in df_my_eval_raw.columns else "P_EQ"

                    df_work = df_my_eval_raw.copy()
                    df_work["_s_cln"] = df_work[s_c].apply(clean_key)
                    df_work["_m_num"] = df_work[tm_c].apply(extract_month_num) if tm_c in df_work.columns else None

                    df_dated = df_work[df_work["_m_num"].notna()].copy()
                    if df_dated.empty:
                        df_dated = df_work.copy()
                        df_dated["_m_num"] = 0

                    df_dated = df_dated.drop_duplicates(subset=["_s_cln", "_m_num"], keep="last")

                    school_month_order = [8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 0]
                    present_months = [m for m in school_month_order if m in df_dated["_m_num"].unique()]
                    month_cols_used = [f"Tháng {int(m)}" if m > 0 else "Đánh giá chung" for m in present_months]

                    std_tu_col = "teacher_user" if "teacher_user" in st.session_state.students_df.columns else "Teacher_User"
                    std_nm_col = "student_name" if "student_name" in st.session_state.students_df.columns else "Student_Name"
                    roster_df = filter_teacher_records(st.session_state.students_df, std_tu_col, user_key, user_info['name'])
                    roster_names = roster_df[std_nm_col].tolist() if not roster_df.empty and std_nm_col in roster_df.columns else []

                    unique_stds = []
                    seen_s = set()
                    for rn in roster_names:
                        rk = clean_key(rn)
                        if rk and rk not in seen_s:
                            seen_s.add(rk)
                            unique_stds.append((rk, rn))
                    for _, r in df_dated.iterrows():
                        rk = r["_s_cln"]
                        if rk and rk not in seen_s:
                            seen_s.add(rk)
                            unique_stds.append((rk, str(r[s_c]).strip()))

                    pivot_rows = []
                    latest_eval_rows = []
                    for _, (sk, s_display) in enumerate(unique_stds, start=1):
                        sub_s = df_dated[df_dated["_s_cln"] == sk]
                        if sub_s.empty:
                            continue
                        row_dict = {"STT": len(pivot_rows) + 1, "Tên học sinh": s_display}
                        scores_in_order = []
                        latest_rec = None
                        for m_num, m_col_lbl in zip(present_months, month_cols_used):
                            m_sub = sub_s[sub_s["_m_num"] == m_num]
                            if not m_sub.empty:
                                rec_m = m_sub.iloc[-1]
                                val_p = round(float(pd.to_numeric(rec_m.get(peq_c, 0), errors='coerce') or 0.0), 2)
                                row_dict[m_col_lbl] = val_p
                                scores_in_order.append(val_p)
                                latest_rec = rec_m
                            else:
                                row_dict[m_col_lbl] = "-"

                        if scores_in_order:
                            latest_sc = scores_in_order[-1]
                            first_sc = scores_in_order[0]
                            delta_yr = round(latest_sc - first_sc, 2)
                            grp_latest = "DUY TRÌ" if latest_sc >= 3.2 else ("CẦN CẢI THIỆN" if latest_sc >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")
                            row_dict["Điểm mới nhất"] = latest_sc
                            row_dict["Biến thiên"] = f"{delta_yr:+.2f}" if len(scores_in_order) >= 2 else "+0.00"
                            row_dict["Trạng thái mới nhất"] = grp_latest
                            if latest_rec is not None:
                                latest_eval_rows.append(latest_rec)
                        else:
                            row_dict["Điểm mới nhất"] = 0.0
                            row_dict["Biến thiên"] = "+0.00"
                            row_dict["Trạng thái mới nhất"] = "CHƯA ĐÁNH GIÁ"

                        pivot_rows.append(row_dict)

                    df_pivot_show = pd.DataFrame(pivot_rows)
                    st.dataframe(df_pivot_show, use_container_width=True, hide_index=True)

                    if latest_eval_rows:
                        render_eq_charts(pd.DataFrame(latest_eval_rows), f"LỚP {user_info.get('class_name', '')} (MỚI NHẤT)")

                df_eval_to_download_xlsx = create_styled_yearly_pivot_xlsx(
                    df_pivot_show, month_cols_used, user_info.get('class_name', 'Lớp'),
                    user_info['name'], user_info['campus'], rpt_year
                )
                df_eval_to_download_csv = df_pivot_show
                eval_dl_label_xlsx = "📥 Xuất Bảng Tổng Hợp EQ Cả Năm Theo Tháng (.xlsx - Chuẩn Màu)"
                eval_dl_name_xlsx = f"Bao_Cao_EQ_Ca_Nam_Theo_Thang_{user_info['name']}_{datetime.today().strftime('%Y%m%d')}.xlsx"

            else:
                if not df_my_eval_raw.empty:
                    tm_c = "term" if "term" in df_my_eval_raw.columns else "Term"
                    s_c = "student" if "student" in df_my_eval_raw.columns else "Student"
                    df_my_eval = df_my_eval_raw[df_my_eval_raw[tm_c].apply(lambda v: is_term_match(v, rpt_mode))].copy()
                    if not df_my_eval.empty:
                        df_my_eval["_s_cln"] = df_my_eval[s_c].apply(clean_key)
                        df_my_eval = df_my_eval.drop_duplicates(subset=["_s_cln"], keep="last").drop(columns=["_s_cln"]).reset_index(drop=True)
                else:
                    df_my_eval = pd.DataFrame()

                df_my_eval_export = format_evaluations_export(df_my_eval)
                st.dataframe(df_my_eval_export, use_container_width=True, hide_index=True)

                if not df_my_eval.empty:
                    render_eq_charts(df_my_eval, f"LỚP {user_info.get('class_name', '')} ({rpt_mode.upper()})")

                df_eval_to_download_xlsx = create_styled_evaluations_xlsx(
                    df_my_eval_export, user_info.get('class_name', 'Lớp'),
                    user_info['name'], user_info['campus'], rpt_mode, rpt_year
                )
                df_eval_to_download_csv = df_my_eval_export
                eval_dl_label_xlsx = f"📥 Xuất Bảng Đánh Giá EQ {rpt_mode} (.xlsx - Chuẩn Mẫu Có Màu)"
                eval_dl_name_xlsx = f"Bao_Cao_EQ_Lop_{rpt_mode.replace(' ', '_')}_{user_info['name']}_{datetime.today().strftime('%Y%m%d')}.xlsx"

            st.markdown("---")
            st.markdown("##### 2. Bảng Xu Hướng & So Sánh EQ Của Lớp")

            tc_col = "teacher" if "teacher" in st.session_state.comparisons_df.columns else "Teacher"
            df_my_comp = filter_teacher_records(st.session_state.comparisons_df, tc_col, user_key, user_info['name'])
            if not df_my_comp.empty:
                cy_c = "school_year" if "school_year" in df_my_comp.columns else "School_Year"
                if cy_c in df_my_comp.columns:
                    df_my_comp = df_my_comp[df_my_comp[cy_c].apply(lambda v: is_year_match(v, rpt_year))].copy()
                cs_c = "student" if "student" in df_my_comp.columns else "Student"
                cp1_c = "period_1" if "period_1" in df_my_comp.columns else "Period_1"
                cp2_c = "period_2" if "period_2" in df_my_comp.columns else "Period_2"
                df_my_comp["_cs"] = df_my_comp[cs_c].apply(clean_key)
                df_my_comp["_cp1"] = df_my_comp[cp1_c].apply(clean_key)
                df_my_comp["_cp2"] = df_my_comp[cp2_c].apply(clean_key)
                df_my_comp = df_my_comp.drop_duplicates(subset=["_cs", "_cp1", "_cp2"], keep="last").drop(columns=["_cs", "_cp1", "_cp2"]).reset_index(drop=True)

            df_my_comp_export = format_comparisons_export(df_my_comp)
            st.dataframe(df_my_comp_export, use_container_width=True, hide_index=True)
            st.markdown("##### 📊 Thống Kê Biến Thiên EQ Toàn Lớp")
            st.table(calculate_class_stats(df_my_comp))

            col_dwn1, col_dwn2, col_dwn3 = st.columns(3)
            with col_dwn1:
                st.download_button(
                    eval_dl_label_xlsx,
                    df_eval_to_download_xlsx,
                    eval_dl_name_xlsx,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            with col_dwn2:
                st.download_button(
                    "📄 Xuất Bảng Tổng Hợp EQ (.csv)",
                    df_eval_to_download_csv.to_csv(index=False).encode('utf-8-sig'),
                    eval_dl_name_xlsx.replace(".xlsx", ".csv"),
                    "text/csv"
                )
            with col_dwn3:
                comp_xlsx_l = create_styled_comparisons_xlsx(
                    df_my_comp_export, user_info.get('class_name', 'Lớp'),
                    user_info['name'], user_info['campus'], rpt_year, 'Đợt 1', 'Đợt 2'
                )
                st.download_button(
                    "📥 Xuất Bảng Xu Hướng EQ Lớp (.xlsx - Có Màu)",
                    comp_xlsx_l,
                    f"Bang_Xu_Huong_EQ_Lop_{user_info['name']}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
