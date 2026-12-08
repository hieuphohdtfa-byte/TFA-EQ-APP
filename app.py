import re
import streamlit as st
import pandas as pd
import requests
import os
import json
from datetime import datetime
import plotly.express as px
import plotly.graph_objects as go

# -----------------------------------------------------------------------------
# 🔗 KẾT NỐI VỚI GOOGLE SHEET QUA WEB APP URL
# -----------------------------------------------------------------------------
GAS_URL = "https://script.google.com/macros/s/AKfycbwYyCVKVPrIw80fR13LysE3yZz2OrZRhPlfeymEJ6j-g_GkEfWtnauvNzfKJnEQYWNeqA/exec"

# -----------------------------------------------------------------------------
# 🛠️ HÀM HỖ TRỢ CHUẨN HÓA MÃ CHUỖI & TÌM KIẾM AN TOÀN TUYỆT ĐỐI
# -----------------------------------------------------------------------------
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

def safe_float(val, default=0.0):
    if val is None or pd.isna(val):
        return default
    s = str(val).strip().replace(",", ".")
    if s.lower() in ["", "nan", "none", "null", "-", "—"]:
        return default
    try:
        return float(s)
    except Exception:
        return default

def clean_str_val(val):
    if val is None or pd.isna(val):
        return ""
    s = str(val).strip()
    if s.lower() in ["nan", "none", "null"]:
        return ""
    return s

def clean_date_str(val):
    s = clean_str_val(val)
    if not s:
        return ""
    if "T" in s and ("Z" in s or "+" in s or re.match(r"^\d{4}-\d{2}-\d{2}", s)):
        try:
            dt = pd.to_datetime(s, utc=True)
            dt_vn = dt + pd.Timedelta(hours=7)
            return dt_vn.strftime("%d/%m/%Y")
        except Exception:
            pass
    m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        return f"{m_iso.group(3)}/{m_iso.group(2)}/{m_iso.group(1)}"
    m_dmy = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m_dmy:
        return f"{int(m_dmy.group(1)):02d}/{int(m_dmy.group(2)):02d}/{m_dmy.group(3)}"
    return s

def extract_month_num(term_val, date_val=None):
    t_str = clean_str_val(term_val).lower()
    m = re.search(r"(?:tháng|thang|thg|t)\s*0*(\d{1,2})\b", t_str)
    if m:
        num = int(m.group(1))
        if 1 <= num <= 12:
            return num
    m2 = re.match(r"^\s*0*(\d{1,2})\s*$", t_str)
    if m2:
        num = int(m2.group(1))
        if 1 <= num <= 12:
            return num
    if date_val is not None:
        d_clean = clean_date_str(date_val)
        m_d = re.match(r"^\d{2}/(\d{2})/\d{4}$", d_clean)
        if m_d:
            num = int(m_d.group(1))
            if 1 <= num <= 12:
                return num
    return None

def is_year_match(val_in_df, target_year):
    if not target_year or target_year in ["Tất cả năm học", "ALL", ""]:
        return True
    v_str = clean_str_val(val_in_df)
    if not v_str:
        return False
    return clean_key(v_str) == clean_key(target_year)

def filter_teacher_records(df, col_name, teacher_user, teacher_name):
    if df is None or df.empty or col_name not in df.columns:
        return pd.DataFrame()
    u_cln = clean_key(teacher_user)
    n_cln = clean_key(teacher_name)
    mask = df[col_name].apply(lambda v: clean_key(v) in [u_cln, n_cln] and clean_key(v) != "")
    return df[mask].copy()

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
def auto_map_daily_to_criteria(student_name, teacher_name, daily_df):
    if daily_df is None or daily_df.empty:
        return None
    
    t_col = "teacher" if "teacher" in daily_df.columns else "Teacher"
    s_col = "student" if "student" in daily_df.columns else "Student"
    
    std_logs = daily_df[
        (daily_df[s_col].apply(clean_key) == clean_key(student_name)) & 
        (daily_df[t_col].apply(clean_key) == clean_key(teacher_name))
    ]
    if std_logs.empty:
        return None
        
    neg_emotions_count = 0
    pos_emotions_count = 0
    absent_days = 0
    total_logs = 0
    
    context_evidences = []
    tc5_signals = []
    tc4_signals = []
    tc3_signals = []
    
    emo_col = "emotions" if "emotions" in std_logs.columns else "Emotions"
    note_col = "note" if "note" in std_logs.columns else "Note"
    interv_col = "intervention" if "intervention" in std_logs.columns else "Intervention"
    date_col = "date" if "date" in std_logs.columns else "Date"
    
    for _, row in std_logs.iterrows():
        emotions_text = str(row.get(emo_col, ''))
        note = str(row.get(note_col, '')).strip()
        interv = str(row.get(interv_col, '')).strip()
        dt_str = str(row.get(date_col, ''))
        raw_dj = str(row.get("details_json", row.get("Details_Json", "")))
        if "Nghỉ học" in emotions_text or '"_attendance": "absent"' in raw_dj or "[VẮNG MẶT]" in note:
            absent_days += 1
            continue
        total_logs += 1
        
        has_neg = any(neg_e in emotions_text for neg_e in ["Buồn", "Giận", "Lo lắng"])
        has_pos = any(pos_e in emotions_text for pos_e in ["Vui", "Hào hứng", "Yêu thương", "Tự hào"])
        
        if has_neg: neg_emotions_count += 1
        if has_pos: pos_emotions_count += 1
        
        if "Đón trẻ" in emotions_text or "Trả trẻ" in emotions_text or "Tình huống phát sinh" in emotions_text:
            if "Giận" in emotions_text or "Buồn" in emotions_text or "Lo lắng" in emotions_text:
                tc5_signals.append(1 if "khóc" in note.lower() or "ăn vạ" in note.lower() else 2)
            else:
                tc5_signals.append(4 if "tự giác" in note.lower() or "chủ động" in note.lower() else 3)
                
        if "Hoạt động chiều" in emotions_text or "Hoạt động có chủ đích" in emotions_text:
            if "Yêu thương" in emotions_text or "Tự hào" in emotions_text or "an ủi" in note.lower() or "chia sẻ" in note.lower():
                tc4_signals.append(4 if "chủ động" in note.lower() or "hòa giải" in note.lower() else 3)
            elif "Giận" in emotions_text:
                tc4_signals.append(1 if "đánh" in note.lower() or "tranh đồ" in note.lower() else 2)
                
        if interv:
            if "tự dịu" in interv.lower() or "góc bình tĩnh" in interv.lower() or "ngay" in interv.lower():
                tc3_signals.append(4)
            elif "ôm" in interv.lower() or "dỗ" in interv.lower() or "nhắc" in interv.lower():
                tc3_signals.append(3 if "ngoan" in interv.lower() or "nghe lời" in interv.lower() else 2)
            elif "khóc lâu" in interv.lower() or "không nghe" in interv.lower():
                tc3_signals.append(1)
                
        if note or interv or has_neg:
            ev_item = f"• {dt_str}: {emotions_text}"
            if note: ev_item += f" | Bối cảnh: {note}"
            if interv: ev_item += f" | Cô hỗ trợ: {interv}"
            context_evidences.append(ev_item)

    if total_logs == 0:
        return None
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
    
    evidence_str = "\n".join(context_evidences[:5]) if context_evidences else "Bé sinh hoạt và học tập ổn định theo thời khóa biểu trong tháng."
    abs_note_str = f" (vắng {absent_days} ngày)" if absent_days > 0 else ""
    auto_context = f"Dựa trên {total_logs} ngày đi học{abs_note_str} được theo dõi trong tháng:\n{evidence_str}"
    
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

# -----------------------------------------------------------------------------
# 3. DỮ LIỆU TÀI KHOẢN MẶC ĐỊNH & HÀM ĐỒNG BỘ GOOGLE SHEET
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
    return remove_accents(str(k)).lower().replace(" ", "").replace("_", "").replace("/", "").replace("(", "").replace(")", "")

def get_row_value(row_dict, target_keys, default=''):
    if not isinstance(row_dict, dict):
        return default
    clean_r = {clean_dict_key(k): str(v).strip() if v is not None else '' for k, v in row_dict.items()}
    for tk in target_keys:
        clean_tk = clean_dict_key(tk)
        if clean_tk in clean_r and clean_r[clean_tk] != '':
            return clean_r[clean_tk]
    return default

def is_campus_match(val_in_df, target_code, target_name):
    if not val_in_df or str(val_in_df).strip() in ['', 'nan', 'none']:
        return True
    v_clean = clean_key(remove_accents(val_in_df))
    code_clean = clean_key(target_code)
    name_clean = clean_key(remove_accents(target_name))
    
    if v_clean == code_clean or v_clean == name_clean:
        return True
    if code_clean and len(code_clean) >= 2 and (v_clean == code_clean or f" {code_clean} " in f" {v_clean} "):
        return True
    if len(v_clean) > 3 and len(name_clean) > 3 and (v_clean in name_clean or name_clean in v_clean):
        return True
    return False

def is_class_match(val_in_df, target_class):
    if not val_in_df or str(val_in_df).strip() in ['', 'nan', 'none', 'Tất cả các lớp']:
        return True
    v_clean = clean_key(remove_accents(val_in_df))
    t_clean = clean_key(remove_accents(target_class))
    if v_clean == t_clean: return True
    if ('3-4' in v_clean and '3-4' in t_clean) or ('pre-school' in v_clean and 'pre-school' in t_clean): return True
    if ('4-5' in v_clean and '4-5' in t_clean) or ('kindergarten' in v_clean and 'kindergarten' in t_clean): return True
    if ('5-6' in v_clean and '5-6' in t_clean) or ('pre-primary' in v_clean and 'pre-primary' in t_clean): return True
    return False

def is_term_match(val_in_df, target_term):
    if not val_in_df or str(val_in_df).strip() in ['', 'nan', 'none', 'Tất cả kỳ/tháng']:
        return True
    v_clean = clean_key(remove_accents(val_in_df))
    t_clean = clean_key(remove_accents(target_term))
    if v_clean == t_clean: return True
    if t_clean in v_clean or v_clean in t_clean: return True
    return False

def filter_records_multilevel(df, campus_code="ALL", campus_name="", class_type="Tất cả các lớp", school_year="Tất cả năm học", term_val="Tất cả kỳ/tháng", teacher_name="Tất cả giáo viên", student_name="Tất cả học sinh"):
    if df is None or df.empty:
        return pd.DataFrame()
    filtered = df.copy()
    
    if campus_code != "ALL" and campus_name:
        c_col = "campus" if "campus" in filtered.columns else "Campus"
        if c_col in filtered.columns:
            filtered = filtered[filtered[c_col].apply(lambda v: is_campus_match(v, campus_code, campus_name))]
            
    if class_type and class_type != "Tất cả các lớp":
        cls_col = "class" if "class" in filtered.columns else "Class"
        if cls_col in filtered.columns:
            filtered = filtered[filtered[cls_col].apply(lambda v: is_class_match(v, class_type))]
            
    if school_year and school_year != "Tất cả năm học":
        y_col = "school_year" if "school_year" in filtered.columns else "School_Year"
        if y_col in filtered.columns:
            filtered = filtered[filtered[y_col].apply(lambda v: clean_key(v) == clean_key(school_year))]
            
    if term_val and term_val != "Tất cả kỳ/tháng":
        t_col = "term" if "term" in filtered.columns else "Term"
        if t_col in filtered.columns:
            filtered = filtered[filtered[t_col].apply(lambda v: is_term_match(v, term_val))]
            
    if teacher_name and teacher_name != "Tất cả giáo viên":
        tch_col = "teacher" if "teacher" in filtered.columns else "Teacher"
        if tch_col in filtered.columns:
            filtered = filtered[filtered[tch_col].apply(lambda v: is_teacher_match(v, teacher_name, teacher_name))]
            
    if student_name and student_name != "Tất cả học sinh":
        std_col = "student" if "student" in filtered.columns else "Student"
        if std_col in filtered.columns:
            filtered = filtered[filtered[std_col].apply(lambda v: is_student_match(v, student_name))]
            
    return filtered

def synthesize_daily_logs_report(daily_df, campus_code="ALL", campus_name="", class_type="Tất cả các lớp", school_year="2025 - 2026", term_val="Tháng 10", teacher_name="Tất cả giáo viên", student_name="Tất cả học sinh"):
    if daily_df is None or daily_df.empty:
        return pd.DataFrame()
        
    filtered_d = filter_records_multilevel(daily_df, campus_code=campus_code, campus_name=campus_name, class_type=class_type, school_year="Tất cả năm học", term_val="Tất cả kỳ/tháng", teacher_name=teacher_name, student_name=student_name)
    
    if filtered_d.empty:
        return pd.DataFrame()
        
    t_col = "teacher" if "teacher" in filtered_d.columns else "Teacher"
    s_col = "student" if "student" in filtered_d.columns else "Student"
    c_col = "campus" if "campus" in filtered_d.columns else "Campus"
    cls_col = "class" if "class" in filtered_d.columns else "Class"
    
    unique_pairs = filtered_d[[s_col, t_col, c_col, cls_col]].drop_duplicates()
    
    synth_rows = []
    for idx, p_row in unique_pairs.iterrows():
        std_n = str(p_row[s_col]).strip()
        tch_n = str(p_row[t_col]).strip()
        cmp_n = str(p_row[c_col]).strip()
        cl_n = str(p_row[cls_col]).strip()
        
        if not std_n: continue
        
        mapped = auto_map_daily_to_criteria(std_n, tch_n, filtered_d, teacher_key=tch_n)
        if mapped:
            synth_rows.append({
                "STT": len(synth_rows) + 1,
                "Ngày đánh giá": datetime.today().strftime("%d/%m/%Y"),
                "Tên học sinh": std_n,
                "Lớp": cl_n,
                "Cơ sở": cmp_n,
                "Giáo viên": tch_n,
                "Năm học": school_year,
                "Kỳ / Tháng": term_val,
                "TC1": mapped["TC1"],
                "TC2": mapped["TC2"],
                "TC3": mapped["TC3"],
                "TC4": mapped["TC4"],
                "TC5": mapped["TC5"],
                "TC6": mapped["TC6"],
                "Điểm TB (PEQ)": mapped["P_EQ"],
                "Nhóm Trạng Thái": mapped["Group_Clean"],
                "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)": mapped["Context"],
                "Kết luận xu hướng": mapped["Conclusion"],
                "Kế hoạch tác động tiếp theo": mapped["Plan"]
            })
            
    return pd.DataFrame(synth_rows)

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
    return remove_accents(str(k)).lower().replace(" ", "").replace("_", "").replace("/", "").replace("(", "").replace(")", "")

def get_row_value(row_dict, target_keys, default=''):
    if not isinstance(row_dict, dict):
        return default
    clean_r = {clean_dict_key(k): str(v).strip() if v is not None else '' for k, v in row_dict.items()}
    for tk in target_keys:
        clean_tk = clean_dict_key(tk)
        if clean_tk in clean_r and clean_r[clean_tk] != '':
            return clean_r[clean_tk]
    return default

def is_teacher_match(val, teacher_key, teacher_name):
    if val is None or pd.isna(val) or str(val).strip() == "":
        return True
    v_clean = clean_key(val)
    if not v_clean:
        return True
    k_clean = clean_key(teacher_key)
    n_clean = clean_key(teacher_name)
    if v_clean in [k_clean, n_clean]:
        return True
    v_digits = "".join(c for c in v_clean if c.isdigit())
    k_digits = "".join(c for c in k_clean if c.isdigit())
    if v_digits and k_digits and (v_digits == k_digits or v_digits in k_digits or k_digits in v_digits):
        return True
    v_words = set(v_clean.replace("_", " ").split())
    n_words = set(n_clean.replace("_", " ").split())
    if v_words and n_words and (v_words.issubset(n_words) or n_words.issubset(v_words)):
        return True
    return False

def is_student_match(val_in_df, target_student):
    if val_in_df is None or pd.isna(val_in_df):
        return False
    v_clean = clean_key(val_in_df)
    t_clean = clean_key(target_student)
    if not v_clean or not t_clean:
        return False
    if v_clean == t_clean:
        return True
    v_nob = v_clean[2:].strip() if v_clean.startswith("be") else v_clean
    t_nob = t_clean[2:].strip() if t_clean.startswith("be") else t_clean
    if v_nob == t_nob:
        return True
    if len(v_nob) > 3 and len(t_nob) > 3 and (v_nob in t_nob or t_nob in v_nob):
        return True
    return False

def is_campus_match(val_in_df, target_code, target_name):
    if not val_in_df or str(val_in_df).strip() in ['', 'nan', 'none']:
        return True
    v_clean = clean_key(remove_accents(val_in_df))
    code_clean = clean_key(target_code)
    name_clean = clean_key(remove_accents(target_name))
    
    if v_clean == code_clean or v_clean == name_clean:
        return True
    if code_clean and len(code_clean) >= 2 and (v_clean == code_clean or f" {code_clean} " in f" {v_clean} "):
        return True
    if len(v_clean) > 3 and len(name_clean) > 3 and (v_clean in name_clean or name_clean in v_clean):
        return True
    return False

def is_class_match(val_in_df, target_class):
    if not val_in_df or str(val_in_df).strip() in ['', 'nan', 'none', 'Tất cả các lớp']:
        return True
    v_clean = clean_key(remove_accents(val_in_df))
    t_clean = clean_key(remove_accents(target_class))
    if v_clean == t_clean: return True
    if ('3-4' in v_clean and '3-4' in t_clean) or ('pre-school' in v_clean and 'pre-school' in t_clean): return True
    if ('4-5' in v_clean and '4-5' in t_clean) or ('kindergarten' in v_clean and 'kindergarten' in t_clean): return True
    if ('5-6' in v_clean and '5-6' in t_clean) or ('pre-primary' in v_clean and 'pre-primary' in t_clean): return True
    return False

def is_term_match(val_in_df, target_term):
    if not val_in_df or str(val_in_df).strip() in ['', 'nan', 'none', 'Tất cả kỳ/tháng']:
        return True
    v_clean = clean_key(remove_accents(val_in_df))
    t_clean = clean_key(remove_accents(target_term))
    if v_clean == t_clean: return True
    if t_clean in v_clean or v_clean in t_clean: return True
    return False

def filter_records_multilevel(df, campus_code="ALL", campus_name="", class_type="Tất cả các lớp", school_year="Tất cả năm học", term_val="Tất cả kỳ/tháng", teacher_name="Tất cả giáo viên", student_name="Tất cả học sinh"):
    if df is None or df.empty:
        return pd.DataFrame()
    filtered = df.copy()
    
    if campus_code != "ALL" and campus_name:
        c_col = "campus" if "campus" in filtered.columns else "Campus"
        if c_col in filtered.columns:
            filtered = filtered[filtered[c_col].apply(lambda v: is_campus_match(v, campus_code, campus_name))]
            
    if class_type and class_type != "Tất cả các lớp":
        cls_col = "class" if "class" in filtered.columns else "Class"
        if cls_col in filtered.columns:
            filtered = filtered[filtered[cls_col].apply(lambda v: is_class_match(v, class_type))]
            
    if school_year and school_year != "Tất cả năm học":
        y_col = "school_year" if "school_year" in filtered.columns else "School_Year"
        if y_col in filtered.columns:
            filtered = filtered[filtered[y_col].apply(lambda v: clean_key(v) == clean_key(school_year))]
            
    if term_val and term_val != "Tất cả kỳ/tháng":
        t_col = "term" if "term" in filtered.columns else "Term"
        if t_col in filtered.columns:
            filtered = filtered[filtered[t_col].apply(lambda v: is_term_match(v, term_val))]
            
    if teacher_name and teacher_name != "Tất cả giáo viên":
        tch_col = "teacher" if "teacher" in filtered.columns else "Teacher"
        if tch_col in filtered.columns:
            filtered = filtered[filtered[tch_col].apply(lambda v: is_teacher_match(v, teacher_name, teacher_name))]
            
    if student_name and student_name != "Tất cả học sinh":
        std_col = "student" if "student" in filtered.columns else "Student"
        if std_col in filtered.columns:
            filtered = filtered[filtered[std_col].apply(lambda v: is_student_match(v, student_name))]
            
    return filtered

def synthesize_daily_logs_report(daily_df, campus_code="ALL", campus_name="", class_type="Tất cả các lớp", school_year="2025 - 2026", term_val="Tháng 10", teacher_name="Tất cả giáo viên", student_name="Tất cả học sinh"):
    if daily_df is None or daily_df.empty:
        return pd.DataFrame()
        
    filtered_d = filter_records_multilevel(daily_df, campus_code=campus_code, campus_name=campus_name, class_type=class_type, school_year="Tất cả năm học", term_val="Tất cả kỳ/tháng", teacher_name=teacher_name, student_name=student_name)
    
    if filtered_d.empty:
        return pd.DataFrame()
        
    t_col = "teacher" if "teacher" in filtered_d.columns else "Teacher"
    s_col = "student" if "student" in filtered_d.columns else "Student"
    c_col = "campus" if "campus" in filtered_d.columns else "Campus"
    cls_col = "class" if "class" in filtered_d.columns else "Class"
    
    unique_pairs = filtered_d[[s_col, t_col, c_col, cls_col]].drop_duplicates()
    
    synth_rows = []
    for idx, p_row in unique_pairs.iterrows():
        std_n = str(p_row[s_col]).strip()
        tch_n = str(p_row[t_col]).strip()
        cmp_n = str(p_row[c_col]).strip()
        cl_n = str(p_row[cls_col]).strip()
        
        if not std_n: continue
        
        mapped = auto_map_daily_to_criteria(std_n, tch_n, filtered_d, teacher_key=tch_n)
        if mapped:
            synth_rows.append({
                "STT": len(synth_rows) + 1,
                "Ngày đánh giá": datetime.today().strftime("%d/%m/%Y"),
                "Tên học sinh": std_n,
                "Lớp": cl_n,
                "Cơ sở": cmp_n,
                "Giáo viên": tch_n,
                "Năm học": school_year,
                "Kỳ / Tháng": term_val,
                "TC1": mapped["TC1"],
                "TC2": mapped["TC2"],
                "TC3": mapped["TC3"],
                "TC4": mapped["TC4"],
                "TC5": mapped["TC5"],
                "TC6": mapped["TC6"],
                "Điểm TB (PEQ)": mapped["P_EQ"],
                "Nhóm Trạng Thái": mapped["Group_Clean"],
                "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)": mapped["Context"],
                "Kết luận xu hướng": mapped["Conclusion"],
                "Kế hoạch tác động tiếp theo": mapped["Plan"]
            })
            
    return pd.DataFrame(synth_rows)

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
        std_row["username"] = get_row_value(r, ["username", "user", "tk", "tendangnhap", "taikhoan"])
        std_row["password"] = get_row_value(r, ["password", "pass", "matkhau"])
        std_row["name"] = get_row_value(r, ["name", "hoten", "tengiaovien", "ten"])
        std_row["role"] = get_row_value(r, ["role", "vaitro"])
        std_row["campus_code"] = get_row_value(r, ["campuscode", "macoso", "code"])
        std_row["campus"] = get_row_value(r, ["campus", "coso"])
        std_row["class_name"] = get_row_value(r, ["classname", "class", "lop"])
        std_row["status"] = get_row_value(r, ["status", "trangthai"], default="active")
        if std_row["username"]:
            norm_rows.append(std_row)
            
    df = pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()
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
        std_row = {}
        std_row["teacher_user"] = clean_key(get_row_value(r, ["teacheruser", "teacher", "teacherusername", "tuser", "user", "giaovien", "tkgiaovien"]))
        std_row["student_name"] = get_row_value(r, ["studentname", "student", "sname", "tenhocsinh", "hocsinh", "tenbe", "be"])
        std_row["student_note"] = get_row_value(r, ["studentnote", "note", "ghichu", "luuy"])
        if std_row["student_name"]:
            norm_rows.append(std_row)
    df = pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()
    for c in ["teacher_user", "student_name", "student_note"]:
        if c not in df.columns: df[c] = ""
    return df

def normalize_evaluations_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=["teacher", "campus", "class", "student", "school_year", "term", "eval_date", "tc1", "tc2", "tc3", "tc4", "tc5", "tc6", "p_eq", "group_clean", "context", "conclusion", "plan"])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        std_row = {}
        std_row["teacher"] = get_row_value(r, ["teacher", "giaovien", "tengiaovien"])
        std_row["campus"] = get_row_value(r, ["campus", "coso"])
        std_row["class"] = get_row_value(r, ["class", "lop", "khoilop"])
        std_row["student"] = get_row_value(r, ["student", "hocsinh", "tenhocsinh", "tenbe"])
        std_row["school_year"] = get_row_value(r, ["schoolyear", "namhoc"])
        std_row["term"] = get_row_value(r, ["term", "ky", "kythang"])
        std_row["eval_date"] = get_row_value(r, ["evaldate", "ngay", "ngaydanhgia"])
        std_row["tc1"] = get_row_value(r, ["tc1"], default="0")
        std_row["tc2"] = get_row_value(r, ["tc2"], default="0")
        std_row["tc3"] = get_row_value(r, ["tc3"], default="0")
        std_row["tc4"] = get_row_value(r, ["tc4"], default="0")
        std_row["tc5"] = get_row_value(r, ["tc5"], default="0")
        std_row["tc6"] = get_row_value(r, ["tc6"], default="0")
        std_row["p_eq"] = get_row_value(r, ["peq", "peqscore", "diemtbpeq"], default="0")
        std_row["group_clean"] = get_row_value(r, ["groupclean", "nhom", "nhomtrangthai"])
        std_row["context"] = get_row_value(r, ["context", "boicanh", "boicanhminhchungdienhinhhanhvicuthe"])
        std_row["conclusion"] = get_row_value(r, ["conclusion", "ketluan", "ketluanxuhuong"])
        std_row["plan"] = get_row_value(r, ["plan", "kehoach", "kehoachtacdongtieptheo"])
        if std_row["student"] or std_row["teacher"]:
            norm_rows.append(std_row)
    return pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()

def normalize_dailylogs_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=["teacher", "campus", "class", "student", "date", "routine", "emotions", "note", "intervention", "summary", "details_json"])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        std_row = {}
        std_row["teacher"] = get_row_value(r, ["teacher", "giaovien", "tengiaovien"])
        std_row["campus"] = get_row_value(r, ["campus", "coso"])
        std_row["class"] = get_row_value(r, ["class", "lop", "khoilop"])
        std_row["student"] = get_row_value(r, ["student", "hocsinh", "tenhocsinh", "tenbe"])
        std_row["date"] = get_row_value(r, ["date", "ngay", "ngaynhap"])
        std_row["routine"] = get_row_value(r, ["routine", "hoatdong"])
        std_row["emotions"] = get_row_value(r, ["emotions", "camxuc"])
        std_row["note"] = get_row_value(r, ["note", "ghichu", "boicanh"])
        std_row["intervention"] = get_row_value(r, ["intervention", "canthiep", "cohotro"])
        std_row["summary"] = get_row_value(r, ["summary", "nhanxet", "danhgia"])
        std_row["details_json"] = get_row_value(r, ["detailsjson", "details"])
        if std_row["student"] or std_row["teacher"]:
            norm_rows.append(std_row)
    return pd.DataFrame(norm_rows) if norm_rows else pd.DataFrame()

def normalize_comparisons_df(raw_rows):
    if not raw_rows:
        return pd.DataFrame(columns=["teacher", "campus", "class", "student", "school_year", "comp_type", "period_1", "period_2", "score_term1", "score_term2", "delta", "trend", "conclusion", "plan", "comp_date"])
    norm_rows = []
    for r in raw_rows:
        if not isinstance(r, dict): continue
        std_row = {}
        std_row["teacher"] = get_row_value(r, ["teacher", "giaovien", "tengiaovien"])
        std_row["campus"] = get_row_value(r, ["campus", "coso"])
        std_row["class"] = get_row_value(r, ["class", "lop", "khoilop"])
        std_row["student"] = get_row_value(r, ["student", "hocsinh", "tenhocsinh", "tenbe"])
        std_row["school_year"] = get_row_value(r, ["schoolyear", "namhoc"])
        std_row["comp_type"] = get_row_value(r, ["comptype", "loaisosanh"])
        std_row["period_1"] = get_row_value(r, ["period1", "dot1"])
        std_row["period_2"] = get_row_value(r, ["period2", "dot2"])
        std_row["score_term1"] = get_row_value(r, ["scoreterm1", "diemdot1"], default="0")
        std_row["score_term2"] = get_row_value(r, ["scoreterm2", "diemdot2"], default="0")
        std_row["delta"] = get_row_value(r, ["delta", "bienthien"], default="0")
        std_row["trend"] = get_row_value(r, ["trend", "xuhuong", "xuhuongeq"])
        std_row["conclusion"] = get_row_value(r, ["conclusion", "ketluan", "ketluanxuhuong"])
        std_row["plan"] = get_row_value(r, ["plan", "kehoach", "kehoachtacdongtieptheo"])
        std_row["comp_date"] = get_row_value(r, ["compdate", "ngay", "ngaysosanh"])
        if std_row["student"] or std_row["teacher"]:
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
try:
    import io
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    OPENPYXL_AVAILABLE = True
except Exception:
    OPENPYXL_AVAILABLE = False

def _eval_peq_row(row_dict):
    p = safe_float(row_dict.get("p_eq", row_dict.get("Điểm TB (PEQ)", 0)), 0.0)
    if p <= 0:
        tcs = [safe_float(row_dict.get(k, row_dict.get(k.upper(), 0)), 0.0) for k in ["tc1", "tc2", "tc3", "tc4", "tc5", "tc6"]]
        valid_tcs = [x for x in tcs if x > 0]
        if len(valid_tcs) == 6:
            p = round(sum(valid_tcs) / 6.0, 2)
    return round(p, 2) if p > 0 else 0.0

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

    df_clean = df.copy()
    if "student" in df_clean.columns:
        df_clean = df_clean[df_clean["student"].apply(clean_str_val) != ""].copy()
    if df_clean.empty:
        return pd.DataFrame(columns=cols)

    export_df = pd.DataFrame()
    export_df["STT"] = range(1, len(df_clean) + 1)

    def get_series(c_name):
        if c_name in df_clean.columns:
            return pd.Series([clean_str_val(x) for x in df_clean[c_name].values], index=export_df.index)
        return pd.Series([""] * len(df_clean), index=export_df.index)

    export_df["Ngày đánh giá"] = [clean_date_str(x) for x in get_series("eval_date")]
    export_df["Tên học sinh"] = get_series("student")
    export_df["Lớp"] = get_series("class")
    export_df["Cơ sở"] = get_series("campus")
    export_df["Giáo viên"] = get_series("teacher")
    export_df["Năm học"] = get_series("school_year")
    export_df["Kỳ / Tháng"] = get_series("term")

    for tc in ["tc1", "tc2", "tc3", "tc4", "tc5", "tc6"]:
        export_df[tc.upper()] = [int(round(safe_float(x, 0.0))) for x in get_series(tc)]

    peq_vals = []
    grp_vals = []
    raw_grp = get_series("group_clean").tolist()
    for i in range(len(export_df)):
        p = safe_float(get_series("p_eq").iloc[i], 0.0)
        if p <= 0:
            tcs = [export_df[tc.upper()].iloc[i] for tc in ["tc1", "tc2", "tc3", "tc4", "tc5", "tc6"]]
            if all(x > 0 for x in tcs):
                p = round(sum(tcs) / 6.0, 2)
        peq_vals.append(round(p, 2))
        g = raw_grp[i]
        if not g and p > 0:
            g = "DUY TRÌ" if p >= 3.2 else ("CẦN CẢI THIỆN" if p >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")
        grp_vals.append(g)

    export_df["Điểm TB (PEQ)"] = peq_vals
    export_df["Nhóm Trạng Thái"] = grp_vals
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

    df_clean = df.copy()
    if "student" in df_clean.columns:
        df_clean = df_clean[df_clean["student"].apply(clean_str_val) != ""].copy()
    if df_clean.empty:
        return pd.DataFrame(columns=cols)

    export_df = pd.DataFrame()
    export_df["STT"] = range(1, len(df_clean) + 1)

    def get_series(c_name):
        if c_name in df_clean.columns:
            return pd.Series([clean_str_val(x) for x in df_clean[c_name].values], index=export_df.index)
        return pd.Series([""] * len(df_clean), index=export_df.index)

    export_df["Ngày so sánh"] = [clean_date_str(x) for x in get_series("comp_date")]
    export_df["Tên học sinh"] = get_series("student")
    export_df["Lớp"] = get_series("class")
    export_df["Cơ sở"] = get_series("campus")
    export_df["Giáo viên"] = get_series("teacher")
    export_df["Năm học"] = get_series("school_year")
    export_df["Loại so sánh"] = get_series("comp_type")
    export_df["Đợt 1"] = get_series("period_1")
    s1_vals = [round(safe_float(x, 0.0), 2) for x in get_series("score_term1")]
    export_df["Điểm đợt 1"] = s1_vals
    export_df["Đợt 2"] = get_series("period_2")
    s2_vals = [round(safe_float(x, 0.0), 2) for x in get_series("score_term2")]
    export_df["Điểm đợt 2"] = s2_vals
    d_vals = []
    raw_d = get_series("delta").tolist()
    for i in range(len(export_df)):
        dv = safe_float(raw_d[i], None)
        if dv is None:
            dv = round(s2_vals[i] - s1_vals[i], 2)
        d_vals.append(round(dv, 2))
    export_df["Biến thiên"] = d_vals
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

    col_s1 = "score_term1" if "score_term1" in df_comp.columns else ("Score_Term1" if "Score_Term1" in df_comp.columns else "Điểm đợt 1")
    col_s2 = "score_term2" if "score_term2" in df_comp.columns else ("Score_Term2" if "Score_Term2" in df_comp.columns else "Điểm đợt 2")

    s1_list = [safe_float(x, 0.0) for x in (df_comp[col_s1].tolist() if col_s1 in df_comp.columns else [])]
    s2_list = [safe_float(x, 0.0) for x in (df_comp[col_s2].tolist() if col_s2 in df_comp.columns else [])]

    valid_pairs = [(a, b) for a, b in zip(s1_list, s2_list) if a > 0 or b > 0]
    if not valid_pairs:
        return pd.DataFrame([
            {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm DUY TRÌ (PEQ >= 3.2)", "Đợt 1": "0.00%", "Đợt 2": "0.00%", "Thay đổi (%)": "+0.00%"},
            {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm CẦN CẢI THIỆN (2.0 <= PEQ < 3.2)", "Đợt 1": "0.00%", "Đợt 2": "0.00%", "Thay đổi (%)": "+0.00%"},
            {"Chỉ số thống kê toàn lớp": "Tỉ lệ nhóm HỖ TRỢ ĐẶC BIỆT (PEQ < 2.0)", "Đợt 1": "0.00%", "Đợt 2": "0.00%", "Thay đổi (%)": "+0.00%"}
        ])

    total_stds = len(valid_pairs)
    s1 = pd.Series([p[0] for p in valid_pairs])
    s2 = pd.Series([p[1] for p in valid_pairs])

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

def build_yearly_pivot_df(df_eval, roster_students=None):
    school_month_order = [9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8]
    student_scores = {}
    student_display_name = {}
    found_months = set()

    if roster_students:
        for s_name in roster_students:
            s_cln_txt = clean_str_val(s_name)
            sk = clean_key(s_cln_txt)
            if sk and sk not in student_display_name:
                student_display_name[sk] = s_cln_txt
                student_scores[sk] = {}

    if df_eval is not None and not df_eval.empty:
        s_col = "student" if "student" in df_eval.columns else ("Tên học sinh" if "Tên học sinh" in df_eval.columns else "Student")
        t_col = "term" if "term" in df_eval.columns else ("Kỳ / Tháng" if "Kỳ / Tháng" in df_eval.columns else "Term")
        d_col = "eval_date" if "eval_date" in df_eval.columns else ("Ngày đánh giá" if "Ngày đánh giá" in df_eval.columns else "Eval_Date")

        for _, r in df_eval.iterrows():
            s_raw = clean_str_val(r.get(s_col, ""))
            if not s_raw:
                continue
            sk = clean_key(s_raw)
            if not sk:
                continue
            if sk not in student_display_name:
                student_display_name[sk] = s_raw
                student_scores[sk] = {}

            peq = _eval_peq_row(r.to_dict())
            if peq <= 0:
                continue
            m_num = extract_month_num(r.get(t_col, ""), r.get(d_col, ""))
            if m_num is None:
                continue
            found_months.add(m_num)
            student_scores[sk][m_num] = peq

    ordered_months = [m for m in school_month_order if m in found_months]
    month_cols = [f"Tháng {m}" for m in ordered_months]
    cols = ["STT", "Tên học sinh"] + month_cols + ["Điểm mới nhất", "Biến thiên", "Trạng thái mới nhất"]

    if not student_display_name:
        return pd.DataFrame(columns=cols), ordered_months

    rows = []
    for idx, (sk, s_name) in enumerate(student_display_name.items(), start=1):
        m_map = student_scores.get(sk, {})
        row_d = {"STT": idx, "Tên học sinh": s_name}
        seq_vals = []
        for m in ordered_months:
            col_m = f"Tháng {m}"
            if m in m_map and m_map[m] > 0:
                row_d[col_m] = f"{m_map[m]:.2f}"
                seq_vals.append(m_map[m])
            else:
                row_d[col_m] = "—"

        if seq_vals:
            latest = seq_vals[-1]
            row_d["Điểm mới nhất"] = f"{latest:.2f}"
            if len(seq_vals) >= 2:
                delta = round(seq_vals[-1] - seq_vals[0], 2)
                row_d["Biến thiên"] = f"{delta:+.2f}"
            else:
                row_d["Biến thiên"] = "—"
            row_d["Trạng thái mới nhất"] = "DUY TRÌ" if latest >= 3.2 else ("CẦN CẢI THIỆN" if latest >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")
        else:
            row_d["Điểm mới nhất"] = "—"
            row_d["Biến thiên"] = "—"
            row_d["Trạng thái mới nhất"] = "Chưa có đánh giá"
        rows.append(row_d)

    return pd.DataFrame(rows, columns=cols), ordered_months

def create_styled_evaluations_xlsx(df_export, class_name, teacher_name, campus_name, term_label, school_year):
    if not OPENPYXL_AVAILABLE:
        return df_export.to_csv(index=False).encode("utf-8-sig")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Danh_Gia_EQ_Lop"

    thin = Side(border_style="thin", color="CCCCCC")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_gold = PatternFill("solid", fgColor="FFC107")
    fill_sub = PatternFill("solid", fgColor="FFF8E1")
    fill_green = PatternFill("solid", fgColor="C8E6C9")
    fill_orange = PatternFill("solid", fgColor="FFE082")
    fill_red = PatternFill("solid", fgColor="FFCDD2")

    headers = [
        "STT", "Tên học sinh", "TC1", "TC2", "TC3", "TC4", "TC5", "TC6",
        "Điểm TB (PEQ)", "Nhóm Trạng Thái",
        "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)",
        "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
    ]
    total_cols = len(headers)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    c1 = ws.cell(row=1, column=1, value=f"BẢNG KẾT QUẢ TỔNG HỢP & PHÂN TÍCH XU HƯỚNG EQ CỦA TRẺ ({str(term_label).upper()} - NĂM HỌC {school_year})")
    c1.font = Font(name="Arial", size=13, bold=True, color="1A1A1A")
    c1.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=total_cols)
    c2 = ws.cell(row=2, column=1, value="Tiêu chí đánh giá: TC1: Nhận biết cảm xúc | TC2: Bày tỏ cảm xúc | TC3: Kiềm chế cảm xúc | TC4: Đồng cảm & xã hội | TC5: Thích ứng môi trường | TC6: Lắng nghe & công nhận   |   Thang đo: Mức 1 (1đ) -> Mức 4 (4đ)")
    c2.font = Font(name="Arial", size=9, italic=True, color="333333")
    c2.fill = fill_sub
    c2.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 24

    s_col_n = "Tên học sinh" if (df_export is not None and "Tên học sinh" in df_export.columns) else None
    total_stds = df_export[s_col_n].apply(clean_key).nunique() if (df_export is not None and not df_export.empty and s_col_n) else 0
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=total_cols)
    c3 = ws.cell(row=3, column=1, value=f"Lớp: {class_name}  |  Cơ sở: {campus_name}  |  Giáo viên: {teacher_name}  |  Tổng số học sinh: {total_stds}")
    c3.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
    c3.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[3].height = 22

    for col_idx, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=5, column=col_idx, value=h_text)
        cell.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
        cell.fill = fill_gold
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_all
    ws.row_dimensions[5].height = 30

    curr_row = 6
    if df_export is not None and not df_export.empty:
        for stt, (_, r) in enumerate(df_export.iterrows(), start=1):
            peq_v = safe_float(r.get("Điểm TB (PEQ)", 0), 0.0)
            grp_v = clean_str_val(r.get("Nhóm Trạng Thái", ""))
            vals = [
                stt,
                clean_str_val(r.get("Tên học sinh", "")),
                int(round(safe_float(r.get("TC1", 0), 0))),
                int(round(safe_float(r.get("TC2", 0), 0))),
                int(round(safe_float(r.get("TC3", 0), 0))),
                int(round(safe_float(r.get("TC4", 0), 0))),
                int(round(safe_float(r.get("TC5", 0), 0))),
                int(round(safe_float(r.get("TC6", 0), 0))),
                round(peq_v, 2) if peq_v > 0 else "—",
                grp_v if grp_v else "—",
                clean_str_val(r.get("Bối cảnh/Minh chứng điển hình (hành vi cụ thể)", "")) or "—",
                clean_str_val(r.get("Kết luận xu hướng", "")) or "—",
                clean_str_val(r.get("Kế hoạch tác động tiếp theo", "")) or "—",
            ]
            for ci, v in enumerate(vals, start=1):
                cell = ws.cell(row=curr_row, column=ci, value=v)
                cell.font = Font(name="Arial", size=10)
                cell.border = border_all
                if ci in [1, 3, 4, 5, 6, 7, 8, 9, 10]:
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                if ci == 10:
                    g_up = grp_v.upper()
                    if "DUY TRÌ" in g_up:
                        cell.fill = fill_green
                        cell.font = Font(name="Arial", size=10, bold=True, color="1B5E20")
                    elif "CẢI THIỆN" in g_up:
                        cell.fill = fill_orange
                        cell.font = Font(name="Arial", size=10, bold=True, color="E65100")
                    elif "HỖ TRỢ" in g_up:
                        cell.fill = fill_red
                        cell.font = Font(name="Arial", size=10, bold=True, color="B71C1C")
            ws.row_dimensions[curr_row].height = 38
            curr_row += 1

    curr_row += 1
    ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=total_cols)
    nh = ws.cell(row=curr_row, column=1, value="Thông tin mô tả về công thức tính & hướng dẫn phân loại")
    nh.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
    nh.fill = fill_sub
    nh.border = border_all
    curr_row += 1

    notes = [
        "Công thức tính điểm trung bình các tiêu chí: P_EQ = SUM(TC1 + TC2 + TC3 + TC4 + TC5 + TC6) / 6",
        "• Nhóm Duy trì (Phong độ ổn định): P_EQ từ 3.20 đến 4.00 — Trẻ kiểm soát tốt cảm xúc, hành vi tích cực ổn định. Hướng tác động: Tiếp tục duy trì hoạt động, khuyến khích phát huy vai trò gương mẫu.",
        "• Nhóm Cần cải thiện (Đang phát triển): P_EQ từ 2.00 đến dưới 3.20 — Trẻ có nhận thức cảm xúc nhưng còn cần hỗ trợ thêm khi xảy ra tình huống khó. Hướng tác động: Tăng cường góc bình tĩnh, đặt câu hỏi gợi mở và phản hồi tích cực.",
        "• Nhóm Hỗ trợ đặc biệt (Cần can thiệp): P_EQ dưới 2.00 — Trẻ thường xuyên khó kiểm soát hành vi hoặc thu mình, cần can thiệp chuyên sâu. Hướng tác động: Phối hợp phụ huynh và chuyên gia tâm lý theo sát 1-1.",
    ]
    for nt in notes:
        ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=total_cols)
        nc = ws.cell(row=curr_row, column=1, value=nt)
        nc.font = Font(name="Arial", size=9.5, color="333333")
        nc.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        nc.border = border_all
        ws.row_dimensions[curr_row].height = 24
        curr_row += 1

    widths = [6, 24, 7, 7, 7, 7, 7, 7, 13, 18, 38, 34, 34]
    for ci, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()

def create_styled_yearly_pivot_xlsx(pivot_df, ordered_months, class_name, teacher_name, campus_name, school_year):
    if not OPENPYXL_AVAILABLE:
        return pivot_df.to_csv(index=False).encode("utf-8-sig")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tong_Hop_EQ_Ca_Nam"

    thin = Side(border_style="thin", color="CCCCCC")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_gold = PatternFill("solid", fgColor="FFC107")
    fill_sub = PatternFill("solid", fgColor="FFF8E1")
    fill_green = PatternFill("solid", fgColor="C8E6C9")
    fill_orange = PatternFill("solid", fgColor="FFE082")
    fill_red = PatternFill("solid", fgColor="FFCDD2")

    headers = list(pivot_df.columns)
    total_cols = max(len(headers), 6)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    c1 = ws.cell(row=1, column=1, value=f"BẢNG TỔNG HỢP ĐIỂM EQ THEO TỪNG THÁNG (CẢ NĂM HỌC {school_year})")
    c1.font = Font(name="Arial", size=13, bold=True, color="1A1A1A")
    c1.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    total_stds = len(pivot_df) if pivot_df is not None else 0
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=total_cols)
    c2 = ws.cell(row=2, column=1, value=f"Lớp: {class_name}  |  Cơ sở: {campus_name}  |  Giáo viên: {teacher_name}  |  Sĩ số: {total_stds} học sinh")
    c2.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
    c2.fill = fill_sub
    c2.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 22

    for ci, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=ci, value=h_text)
        cell.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
        cell.fill = fill_gold
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_all
    ws.row_dimensions[4].height = 28

    curr_row = 5
    if pivot_df is not None and not pivot_df.empty:
        for _, r in pivot_df.iterrows():
            for ci, col_n in enumerate(headers, start=1):
                val = r[col_n]
                cell = ws.cell(row=curr_row, column=ci, value=val)
                cell.font = Font(name="Arial", size=10)
                cell.border = border_all
                if col_n == "Tên học sinh":
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="center", vertical="center")

                if col_n.startswith("Tháng ") or col_n == "Điểm mới nhất":
                    num_v = safe_float(val, 0.0)
                    if num_v > 0:
                        if num_v >= 3.2:
                            cell.fill = fill_green
                        elif num_v >= 2.0:
                            cell.fill = fill_orange
                        else:
                            cell.fill = fill_red
                elif col_n == "Biến thiên":
                    dv = safe_float(val, None)
                    if dv is not None and str(val).strip() != "—":
                        if dv > 0:
                            cell.fill = fill_green
                            cell.font = Font(name="Arial", size=10, bold=True, color="1B5E20")
                        elif dv < 0:
                            cell.fill = fill_red
                            cell.font = Font(name="Arial", size=10, bold=True, color="B71C1C")
                elif col_n == "Trạng thái mới nhất":
                    g_up = str(val).upper()
                    if "DUY TRÌ" in g_up:
                        cell.fill = fill_green
                        cell.font = Font(name="Arial", size=10, bold=True, color="1B5E20")
                    elif "CẢI THIỆN" in g_up:
                        cell.fill = fill_orange
                        cell.font = Font(name="Arial", size=10, bold=True, color="E65100")
                    elif "HỖ TRỢ" in g_up:
                        cell.fill = fill_red
                        cell.font = Font(name="Arial", size=10, bold=True, color="B71C1C")
            ws.row_dimensions[curr_row].height = 24
            curr_row += 1

    curr_row += 1
    ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=total_cols)
    nh = ws.cell(row=curr_row, column=1, value="Thông tin giải thích các trường dữ liệu & quy ước màu sắc")
    nh.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
    nh.fill = fill_sub
    nh.border = border_all
    curr_row += 1

    notes = [
        "• Cột Tháng 9 -> Tháng 5: Điểm trung bình EQ (P_EQ) của bé trong từng tháng; ký hiệu '—' nghĩa là tháng đó chưa có bản đánh giá chính thức.",
        "• Cột Điểm mới nhất: Điểm P_EQ ở tháng gần nhất có dữ liệu đánh giá của bé. Cột Biến thiên = Điểm tháng mới nhất - Điểm tháng đầu tiên có dữ liệu (+ là tiến bộ, - là giảm).",
        "• Quy ước màu sắc: Xanh lá = DUY TRÌ (3.20 - 4.00) | Cam vàng = CẦN CẢI THIỆN (2.00 - 3.19) | Đỏ hồng = HỖ TRỢ ĐẶC BIỆT (< 2.00)."
    ]
    for nt in notes:
        ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=total_cols)
        nc = ws.cell(row=curr_row, column=1, value=nt)
        nc.font = Font(name="Arial", size=9.5, color="333333")
        nc.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        nc.border = border_all
        ws.row_dimensions[curr_row].height = 22
        curr_row += 1

    for ci, col_n in enumerate(headers, start=1):
        if col_n == "STT":
            w = 6
        elif col_n == "Tên học sinh":
            w = 24
        elif col_n == "Trạng thái mới nhất":
            w = 22
        else:
            w = 14
        ws.column_dimensions[get_column_letter(ci)].width = w

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()

def create_styled_comparisons_xlsx(df_export, class_name, teacher_name, campus_name, school_year, p1_lbl="Đợt 1", p2_lbl="Đợt 2"):
    if not OPENPYXL_AVAILABLE:
        return df_export.to_csv(index=False).encode("utf-8-sig")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Xu_Huong_EQ_Lop"

    thin = Side(border_style="thin", color="CCCCCC")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_gold = PatternFill("solid", fgColor="FFC107")
    fill_sub = PatternFill("solid", fgColor="FFF8E1")
    fill_green = PatternFill("solid", fgColor="C8E6C9")
    fill_orange = PatternFill("solid", fgColor="FFE082")
    fill_red = PatternFill("solid", fgColor="FFCDD2")

    headers = [
        "STT", "Tên học sinh", "Đợt 1", "Điểm Đợt 1", "Đợt 2", "Điểm Đợt 2",
        "Biến thiên", "Xu hướng EQ", "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
    ]
    total_cols = len(headers)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    c1 = ws.cell(row=1, column=1, value=f"BẢNG XU HƯỚNG PHÁT TRIỂN EQ CỦA TRẺ (NĂM HỌC {school_year})")
    c1.font = Font(name="Arial", size=13, bold=True, color="1A1A1A")
    c1.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=total_cols)
    c2 = ws.cell(row=2, column=1, value="Bảng này so sánh kết quả giữa 2 tháng (hoặc 2 kỳ) để đưa ra nhận định về sự tiến bộ cảm xúc của từng trẻ và toàn lớp")
    c2.font = Font(name="Arial", size=9.5, italic=True, color="333333")
    c2.fill = fill_sub
    c2.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 22

    s_col_n = "Tên học sinh" if (df_export is not None and "Tên học sinh" in df_export.columns) else None
    total_stds = df_export[s_col_n].apply(clean_key).nunique() if (df_export is not None and not df_export.empty and s_col_n) else 0
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=total_cols)
    c3 = ws.cell(row=3, column=1, value=f"Lớp: {class_name}  |  Cơ sở: {campus_name}  |  Giáo viên: {teacher_name}  |  Số học sinh so sánh: {total_stds}")
    c3.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
    c3.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[3].height = 22

    for ci, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=5, column=ci, value=h_text)
        cell.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
        cell.fill = fill_gold
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_all
    ws.row_dimensions[5].height = 28

    curr_row = 6
    if df_export is not None and not df_export.empty:
        for stt, (_, r) in enumerate(df_export.iterrows(), start=1):
            s1_v = round(safe_float(r.get("Điểm đợt 1", 0), 0.0), 2)
            s2_v = round(safe_float(r.get("Điểm đợt 2", 0), 0.0), 2)
            d_v = round(safe_float(r.get("Biến thiên", s2_v - s1_v), 0.0), 2)
            tr_v = clean_str_val(r.get("Xu hướng EQ", ""))
            vals = [
                stt,
                clean_str_val(r.get("Tên học sinh", "")),
                clean_str_val(r.get("Đợt 1", p1_lbl)),
                s1_v if s1_v > 0 else "—",
                clean_str_val(r.get("Đợt 2", p2_lbl)),
                s2_v if s2_v > 0 else "—",
                f"{d_v:+.2f}",
                tr_v if tr_v else "—",
                clean_str_val(r.get("Kết luận xu hướng", "")) or "—",
                clean_str_val(r.get("Kế hoạch tác động tiếp theo", "")) or "—",
            ]
            for ci, v in enumerate(vals, start=1):
                cell = ws.cell(row=curr_row, column=ci, value=v)
                cell.font = Font(name="Arial", size=10)
                cell.border = border_all
                if ci in [1, 3, 4, 5, 6, 7, 8]:
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                if ci == 7:
                    if d_v > 0:
                        cell.fill = fill_green
                        cell.font = Font(name="Arial", size=10, bold=True, color="1B5E20")
                    elif d_v < 0:
                        cell.fill = fill_red
                        cell.font = Font(name="Arial", size=10, bold=True, color="B71C1C")
                elif ci == 8:
                    t_up = tr_v.upper()
                    if "TIẾN BỘ" in t_up or "DUY TRÌ" in t_up:
                        cell.fill = fill_green
                    elif "LƯU Ý" in t_up or "THỤT" in t_up:
                        cell.fill = fill_red
                    else:
                        cell.fill = fill_orange
            ws.row_dimensions[curr_row].height = 34
            curr_row += 1

    curr_row += 1
    ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=total_cols)
    sh = ws.cell(row=curr_row, column=1, value="Thông tin phân tích tổng hợp toàn lớp (Tỉ lệ % các nhóm giữa Đợt 1 và Đợt 2)")
    sh.font = Font(name="Arial", size=10, bold=True, color="1A1A1A")
    sh.fill = fill_sub
    sh.border = border_all
    curr_row += 1

    stats_df = calculate_class_stats(df_export)
    for col_i, h_s in enumerate(["Chỉ số thống kê toàn lớp", "Đợt 1", "Đợt 2", "Thay đổi (%)"], start=1):
        sc = ws.cell(row=curr_row, column=col_i, value=h_s)
        sc.font = Font(name="Arial", size=9.5, bold=True)
        sc.fill = fill_gold
        sc.border = border_all
        sc.alignment = Alignment(horizontal="center", vertical="center")
    curr_row += 1
    for _, sr in stats_df.iterrows():
        for col_i, k_s in enumerate(["Chỉ số thống kê toàn lớp", "Đợt 1", "Đợt 2", "Thay đổi (%)"], start=1):
            sc = ws.cell(row=curr_row, column=col_i, value=sr[k_s])
            sc.font = Font(name="Arial", size=9.5)
            sc.border = border_all
            sc.alignment = Alignment(horizontal="left" if col_i == 1 else "center", vertical="center")
        curr_row += 1

    widths = [6, 24, 16, 12, 16, 12, 12, 22, 34, 34]
    for ci, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()

# -----------------------------------------------------------------------------
# 5. HÀM HỖ TRỢ VẼ BIỂU ĐỒ
# -----------------------------------------------------------------------------
def render_eq_charts(eval_df, title_prefix=""):
    if eval_df is None or eval_df.empty:
        st.info("Chưa có đủ dữ liệu để vẽ biểu đồ trực quan.")
        return

    st.markdown(f"#### 📊 BIỂU ĐỒ TRỰC QUAN PHÂN TÍCH CẢM XÚC EQ {title_prefix.upper()}")
    col_chart1, col_chart2 = st.columns(2)

    grp_col = "group_clean" if "group_clean" in eval_df.columns else ("Group_Clean" if "Group_Clean" in eval_df.columns else "Nhóm Trạng Thái")
    if grp_col in eval_df.columns:
        valid_grp = eval_df[eval_df[grp_col].apply(clean_str_val) != ""][grp_col].apply(clean_str_val)
        counts = valid_grp.value_counts().reset_index()
    else:
        counts = pd.DataFrame()

    if not counts.empty:
        counts.columns = ["Nhóm EQ", "Số lượng"]
        color_map = {"DUY TRÌ": "#4CAF50", "CẦN CẢI THIỆN": "#FF9800", "HỖ TRỢ ĐẶC BIỆT": "#EF5350"}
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
            vals = [safe_float(x, 0.0) for x in eval_df[col_name].tolist()]
            vals = [v for v in vals if v > 0]
            avg_scores.append(round(sum(vals) / len(vals), 2) if vals else 0.0)
        else:
            avg_scores.append(0.0)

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
            
            st.markdown("##### 🔍 Bộ Lọc Dữ Liệu Báo Cáo Chuyên Sâu 6 Cấp (Toàn Trường)")
            c1, c2, c3 = st.columns(3)
            with c1: sa_sel_campus = st.selectbox("1. Chọn Cơ sở:", ["Tất cả cơ sở"] + list(CAMPUS_MAP.values()), key="sa_eval_campus")
            with c2: sa_sel_class = st.selectbox("2. Chọn Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="sa_eval_class")
            with c3: sa_sel_year = st.selectbox("3. Chọn Năm Học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="sa_eval_year")
            
            c4, c5, c6 = st.columns(3)
            with c4:
                month_list = [f"Tháng {m}" for m in range(1, 13)] + ["Kỳ 1", "Kỳ 2"]
                sa_sel_term = st.selectbox("4. Chọn Kỳ/Tháng:", ["Tất cả kỳ/tháng"] + month_list, key="sa_eval_term")
            
            with c5:
                u_df = st.session_state.users_df
                if not u_df.empty and "role" in u_df.columns:
                    t_mask = u_df["role"].apply(clean_key) == "teacher"
                    if sa_sel_campus != "Tất cả cơ sở":
                        t_mask = t_mask & u_df["campus"].apply(lambda v: is_campus_match(v, sa_sel_campus, sa_sel_campus))
                    if sa_sel_class != "Tất cả các lớp":
                        t_mask = t_mask & u_df["class_name"].apply(lambda v: is_class_match(v, sa_sel_class))
                    avail_teachers = u_df[t_mask]["name"].dropna().unique().tolist()
                else:
                    avail_teachers = []
                sa_sel_teacher = st.selectbox("5. Chọn Giáo Viên:", ["Tất cả giáo viên"] + avail_teachers, key="sa_eval_teacher")
                
            with c6:
                s_df = st.session_state.students_df
                if not s_df.empty:
                    if sa_sel_teacher != "Tất cả giáo viên":
                        s_df = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, sa_sel_teacher, sa_sel_teacher))]
                    avail_students = s_df["student_name"].dropna().unique().tolist()
                else:
                    avail_students = []
                sa_sel_student = st.selectbox("6. Chọn Học Sinh:", ["Tất cả học sinh"] + avail_students, key="sa_eval_student")
            
            st.markdown("---")
            
            tab1, tab2 = st.tabs(["📊 1. Báo Cáo Đánh Giá EQ 6 Tiêu Chí (Đã Lưu)", "⚡ 2. TỰ ĐỘNG XUẤT BÁO CÁO EQ TỪ NHẬT KÝ HẰNG NGÀY (DAILY LOGS)"])
            
            with tab1:
                df_eval_raw = st.session_state.evaluations_df
                df_filtered = filter_records_multilevel(df_eval_raw, campus_code="ALL", campus_name=sa_sel_campus, class_type=sa_sel_class, school_year=sa_sel_year, term_val=sa_sel_term, teacher_name=sa_sel_teacher, student_name=sa_sel_student)
                
                df_export = format_evaluations_export(df_filtered)
                st.dataframe(df_export, use_container_width=True)
                
                if not df_filtered.empty:
                    render_eq_charts(df_filtered, "(Đã Lọc)")
                else:
                    st.info("ℹ️ Không tìm thấy đánh giá EQ 6 tiêu chí phù hợp với bộ lọc đã chọn.")
                    
                st.download_button(
                    "📥 Xuất File CSV/Excel Bảng Đánh Giá EQ (Đã Lưu)",
                    df_export.to_csv(index=False).encode('utf-8-sig'),
                    f"Bao_Cao_EQ_TFA_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv",
                    key="sa_eval_download_btn"
                )
                
            with tab2:
                st.markdown("##### ⚡ Tự Động Gom Nhật Ký Cảm Xúc Hằng Ngày & Tổng Hợp Báo Cáo (1-Click)")
                st.caption("BGH/Admin có thể chủ động xuất báo cáo ngay bất kỳ lúc nào từ dữ liệu Nhật ký ngày của trẻ do các cô nhập mà không cần chờ Giáo viên lưu Đánh giá 6 Tiêu chí.")
                
                df_synth = synthesize_daily_logs_report(
                    st.session_state.daily_logs_df,
                    campus_code="ALL", campus_name=sa_sel_campus,
                    class_type=sa_sel_class, school_year=sa_sel_year if sa_sel_year != "Tất cả năm học" else "2025 - 2026",
                    term_val=sa_sel_term if sa_sel_term != "Tất cả kỳ/tháng" else "Tháng 10",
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
            
            st.markdown(f"##### 🔍 Bộ Lọc Dữ Liệu Báo Cáo Cơ Sở {my_code}")
            c1, c2, c3 = st.columns(3)
            with c1: st.info(f"🏢 **Cơ sở:** {my_campus}")
            with c2: ca_sel_class = st.selectbox("1. Chọn Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="ca_eval_class")
            with c3: ca_sel_year = st.selectbox("2. Chọn Năm Học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="ca_eval_year")
            
            c4, c5 = st.columns(2)
            with c4:
                month_list = [f"Tháng {m}" for m in range(1, 13)] + ["Kỳ 1", "Kỳ 2"]
                ca_sel_term = st.selectbox("3. Chọn Kỳ/Tháng:", ["Tất cả kỳ/tháng"] + month_list, key="ca_eval_term")
                
            with c5:
                u_df = st.session_state.users_df
                if not u_df.empty and "role" in u_df.columns:
                    t_mask = (u_df["role"].apply(clean_key) == "teacher") & u_df["campus"].apply(lambda v: is_campus_match(v, my_code, my_campus))
                    if ca_sel_class != "Tất cả các lớp":
                        t_mask = t_mask & u_df["class_name"].apply(lambda v: is_class_match(v, ca_sel_class))
                    avail_teachers = u_df[t_mask]["name"].dropna().unique().tolist()
                else:
                    avail_teachers = []
                ca_sel_teacher = st.selectbox("4. Chọn Giáo Viên:", ["Tất cả giáo viên"] + avail_teachers, key="ca_eval_teacher")
                
            s_df = st.session_state.students_df
            if not s_df.empty:
                if ca_sel_teacher != "Tất cả giáo viên":
                    s_df = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, ca_sel_teacher, ca_sel_teacher))]
                avail_students = s_df["student_name"].dropna().unique().tolist()
            else:
                avail_students = []
            ca_sel_student = st.selectbox("5. Chọn Học Sinh:", ["Tất cả học sinh"] + avail_students, key="ca_eval_student")
            
            st.markdown("---")
            
            tab1, tab2 = st.tabs(["📊 1. Báo Cáo Đánh Giá EQ Cơ Sở (Đã Lưu)", "⚡ 2. TỰ ĐỘNG XUẤT BÁO CÁO EQ TỪ NHẬT KÝ HẰNG NGÀY (DAILY LOGS)"])
            
            with tab1:
                df_eval_raw = st.session_state.evaluations_df
                df_filtered = filter_records_multilevel(df_eval_raw, campus_code=my_code, campus_name=my_campus, class_type=ca_sel_class, school_year=ca_sel_year, term_val=ca_sel_term, teacher_name=ca_sel_teacher, student_name=ca_sel_student)
                
                df_export = format_evaluations_export(df_filtered)
                st.dataframe(df_export, use_container_width=True)
                
                if not df_filtered.empty:
                    render_eq_charts(df_filtered, f"({my_code})")
                else:
                    st.info(f"ℹ️ Không tìm thấy đánh giá EQ 6 tiêu chí phù hợp với bộ lọc tại cơ sở {my_code}.")
                    
                st.download_button(
                    "📥 Xuất File CSV/Excel Báo Cáo EQ Cơ Sở",
                    df_export.to_csv(index=False).encode('utf-8-sig'),
                    f"Bao_Cao_EQ_{my_code}_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv",
                    key="ca_eval_download_btn"
                )
                
            with tab2:
                st.markdown("##### ⚡ Tự Động Gom Nhật Ký Cảm Xúc Hằng Ngày & Tổng Hợp Báo Cáo (1-Click)")
                st.caption("BGH Cơ sở có thể chủ động xuất báo cáo ngay bất kỳ lúc nào từ dữ liệu Nhật ký ngày của trẻ do các cô nhập mà không cần chờ Giáo viên lưu Đánh giá 6 Tiêu chí.")
                
                df_synth = synthesize_daily_logs_report(
                    st.session_state.daily_logs_df,
                    campus_code=my_code, campus_name=my_campus,
                    class_type=ca_sel_class, school_year=ca_sel_year if ca_sel_year != "Tất cả năm học" else "2025 - 2026",
                    term_val=ca_sel_term if ca_sel_term != "Tất cả kỳ/tháng" else "Tháng 10",
                    teacher_name=ca_sel_teacher, student_name=ca_sel_student
                )
                
                if not df_synth.empty:
                    st.dataframe(df_synth, use_container_width=True)
                    st.download_button(
                        "📥 Tải Báo Cáo EQ Tự Động Từ Nhật Ký Ngày (.csv)",
                        df_synth.to_csv(index=False).encode('utf-8-sig'),
                        f"Bao_Cao_EQ_Tu_Dong_Tu_Nhat_Ky_Ngay_{my_code}_{datetime.today().strftime('%Y%m%d')}.csv", "text/csv",
                        key="ca_dl_download_btn"
                    )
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
                        (d_df[d_d_col].astype(str).str.strip() == selected_date_str)
                    )
                    
                    if match_log_mask.any():
                        existing_log = d_df[match_log_mask].iloc[-1]
                
                saved_details_json = {}
                saved_note_context = ""
                saved_note_interv = ""
                saved_summary = ""
                saved_trend = "Duy trì cảm xúc tích cực, vui vẻ cả ngày"
                saved_custom_trend = ""
                saved_is_absent = False
                saved_absent_reason = ""
                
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

                    emo_raw_chk = str(existing_log.get("emotions", existing_log.get("Emotions", ""))).strip()
                    if (isinstance(saved_details_json, dict) and saved_details_json.get("_attendance") == "absent") or emo_raw_chk.startswith("Nghỉ học") or "[VẮNG MẶT]" in saved_note_context:
                        saved_is_absent = True
                        if isinstance(saved_details_json, dict) and saved_details_json.get("_absent_reason"):
                            saved_absent_reason = str(saved_details_json.get("_absent_reason")).strip()
                        elif "Lý do:" in saved_note_context:
                            saved_absent_reason = saved_note_context.split("Lý do:", 1)[1].strip()
                        elif saved_summary:
                            saved_absent_reason = saved_summary

                if existing_log is not None:
                    if saved_is_absent:
                        st.warning(f"🏖️ **Ngày {selected_date_str} — Bé {std_select} NGHỈ HỌC / VẮNG MẶT.** Lý do: **{saved_absent_reason or 'Chưa ghi chi tiết'}**")
                    else:
                        st.success(f"ℹ️ **Đã tìm thấy Nhật ký ngày {selected_date_str} của bé {std_select}.** Bạn có thể xem lại hoặc chỉnh sửa thông tin bên dưới rồi bấm Lưu!")
                else:
                    st.info(f"🗓️ Ngày **{selected_date_str}** chưa có nhật ký. Chọn trạng thái đi học bên dưới để ghi nhận!")

                dynamic_prefix = f"{clean_key(std_select)}_{selected_date_str.replace('/', '_')}"
                att_options = [
                    "✅ Có đi học (Ghi nhận cảm xúc)",
                    "🏖️ Nghỉ học / Vắng mặt (Ghi nhận lý do vắng)"
                ]
                att_status = st.radio(
                    "📋 Trạng thái chuyên cần trong ngày:",
                    att_options,
                    index=1 if saved_is_absent else 0,
                    horizontal=True,
                    key=f"att_status_{dynamic_prefix}"
                )

                if att_status.startswith("🏖️"):
                    abs_presets = [
                        "Nghỉ ốm / Khám bệnh",
                        "Nghỉ phép / Gia đình có việc",
                        "Đi du lịch / Về quê",
                        "Nghỉ lễ / Trường nghỉ",
                        "Nghỉ chưa rõ lý do",
                        "Lý do khác (Tự nhập)..."
                    ]
                    def_abs_idx = abs_presets.index(saved_absent_reason) if saved_absent_reason in abs_presets else (5 if saved_absent_reason else 0)
                    col_ab1, col_ab2 = st.columns(2)
                    with col_ab1:
                        abs_preset = st.selectbox("📌 Chọn nhanh lý do nghỉ:", abs_presets, index=def_abs_idx, key=f"abs_preset_{dynamic_prefix}")
                    with col_ab2:
                        abs_detail = st.text_input(
                            "✍️ Ghi chú chi tiết lý do nghỉ:",
                            value="" if saved_absent_reason in abs_presets else saved_absent_reason,
                            placeholder="VD: Phụ huynh xin nghỉ 2 ngày do bé sốt nhẹ...",
                            key=f"abs_detail_{dynamic_prefix}"
                        )
                    if st.button("💾 LƯU TRẠNG THÁI NGHỈ HỌC & LÝ DO", key=f"btn_save_abs_{dynamic_prefix}"):
                        final_abs_reason = abs_detail.strip() if abs_preset == "Lý do khác (Tự nhập)..." or abs_detail.strip() else abs_preset
                        if abs_preset != "Lý do khác (Tự nhập)..." and abs_detail.strip():
                            final_abs_reason = f"{abs_preset} - {abs_detail.strip()}"
                        if not final_abs_reason:
                            final_abs_reason = "Nghỉ học (Không có dữ liệu cảm xúc)"

                        abs_json = json.dumps({"_attendance": "absent", "_absent_reason": final_abs_reason}, ensure_ascii=False)
                        d_df = st.session_state.daily_logs_df
                        d_t_col = "teacher" if "teacher" in d_df.columns else "Teacher"
                        d_s_col = "student" if "student" in d_df.columns else "Student"
                        d_d_col = "date" if "date" in d_df.columns else "Date"

                        existing_mask = (
                            (d_df[d_t_col].apply(clean_key) == clean_key(user_info['name'])) &
                            (d_df[d_s_col].apply(clean_key) == clean_key(std_select)) &
                            (d_df[d_d_col].astype(str).str.strip() == selected_date_str)
                        )
                        if existing_mask.any():
                            st.session_state.daily_logs_df.loc[existing_mask, "emotions"] = "Nghỉ học / Vắng mặt"
                            st.session_state.daily_logs_df.loc[existing_mask, "note"] = f"[VẮNG MẶT] Lý do: {final_abs_reason}"
                            st.session_state.daily_logs_df.loc[existing_mask, "intervention"] = ""
                            st.session_state.daily_logs_df.loc[existing_mask, "summary"] = f"[VẮNG MẶT] {final_abs_reason}"
                            st.session_state.daily_logs_df.loc[existing_mask, "details_json"] = abs_json
                        else:
                            new_log = pd.DataFrame([{
                                "teacher": user_info['name'], "campus": user_info['campus'],
                                "class": user_info.get('class_name', 'Pre-school (3-4 tuổi)'),
                                "student": std_select, "date": selected_date_str,
                                "routine": "Nghỉ học / Vắng mặt", "emotions": "Nghỉ học / Vắng mặt",
                                "note": f"[VẮNG MẶT] Lý do: {final_abs_reason}", "intervention": "",
                                "summary": f"[VẮNG MẶT] {final_abs_reason}", "details_json": abs_json
                            }])
                            st.session_state.daily_logs_df = pd.concat([st.session_state.daily_logs_df, new_log], ignore_index=True)

                        st.session_state.daily_logs_df["_t"] = st.session_state.daily_logs_df[d_t_col].apply(clean_key)
                        st.session_state.daily_logs_df["_s"] = st.session_state.daily_logs_df[d_s_col].apply(clean_key)
                        st.session_state.daily_logs_df["_d"] = st.session_state.daily_logs_df[d_d_col].astype(str).str.strip()
                        st.session_state.daily_logs_df = st.session_state.daily_logs_df.drop_duplicates(subset=["_t", "_s", "_d"], keep="last").drop(columns=["_t", "_s", "_d"])

                        if save_sheet_to_gas("DailyLogs", st.session_state.daily_logs_df):
                            st.success(f"✅ Đã lưu ghi chú nghỉ học ngày {selected_date_str} cho bé **{std_select}**!")
                            st.rerun()
                else:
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
                                (d_df[d_d_col].astype(str).str.strip() == selected_date_str)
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
            my_stds_df = filter_df_by_clean_col(st.session_state.students_df, t_col, user_key)
            my_stds = my_stds_df[s_col].tolist() if not my_stds_df.empty and s_col in my_stds_df.columns else []
            
            if not my_stds: st.warning("⚠️ Lớp bạn chưa có học sinh.")
            else:
                col_e1, col_e2, col_e3, col_e4 = st.columns([1.5, 1.2, 1.2, 1.2])
                with col_e1: std_eval = st.selectbox("Chọn học sinh:", my_stds)
                with col_e2: eval_school_year = st.selectbox("Năm học:", SCHOOL_YEAR_OPTIONS, index=1)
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
                
                if st.button("⚡ TỰ ĐỘNG TỔNG HỢP EQ THÁNG (1-CLICK TỪ NHẬT KÝ HẰNG NGÀY)"):
                    mapped_res = auto_map_daily_to_criteria(std_eval, user_info['name'], st.session_state.daily_logs_df)
                    if mapped_res:
                        st.session_state[f"tc1_{std_eval}"] = mapped_res["TC1"]
                        st.session_state[f"tc2_{std_eval}"] = mapped_res["TC2"]
                        st.session_state[f"tc3_{std_eval}"] = mapped_res["TC3"]
                        st.session_state[f"tc4_{std_eval}"] = mapped_res["TC4"]
                        st.session_state[f"tc5_{std_eval}"] = mapped_res["TC5"]
                        st.session_state[f"tc6_{std_eval}"] = mapped_res["TC6"]
                        st.session_state[f"ctx_{std_eval}"] = mapped_res["Context"]
                        st.session_state[f"cnc_{std_eval}"] = mapped_res["Conclusion"]
                        st.session_state[f"pln_{std_eval}"] = mapped_res["Plan"]
                        st.success(f"🎉 Đã tự động phân tích nhật ký cho bé **{std_eval}**!")

                curr_crit_map = CRITERIA_DATA.get(curr_age_group, CRITERIA_DATA["Kindergarten (4-5 tuổi)"])
                col_c1, col_c2 = st.columns(2)
                
                def_tc1 = st.session_state.get(f"tc1_{std_eval}", 3)
                def_tc2 = st.session_state.get(f"tc2_{std_eval}", 3)
                def_tc3 = st.session_state.get(f"tc3_{std_eval}", 3)
                def_tc4 = st.session_state.get(f"tc4_{std_eval}", 3)
                def_tc5 = st.session_state.get(f"tc5_{std_eval}", 3)
                def_tc6 = st.session_state.get(f"tc6_{std_eval}", 3)
                
                opts = [1, 2, 3, 4]
                
                with col_c1:
                    st.markdown("##### 1. TC1: Nhận biết cảm xúc bản thân")
                    tc1_val = st.radio("Chọn Mức cho TC1:", options=opts, index=def_tc1-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc1_{std_eval}", horizontal=True)
                    st.info(f"💡 {curr_crit_map['TC1'][tc1_val]}")
                    
                    st.markdown("##### 2. TC2: Gọi tên và diễn đạt cảm xúc")
                    tc2_val = st.radio("Chọn Mức cho TC2:", options=opts, index=def_tc2-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc2_{std_eval}", horizontal=True)
                    st.info(f"💡 {curr_crit_map['TC2'][tc2_val]}")
                    
                    st.markdown("##### 3. TC3: Điều chỉnh và kiểm soát cảm xúc")
                    tc3_val = st.radio("Chọn Mức cho TC3:", options=opts, index=def_tc3-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc3_{std_eval}", horizontal=True)
                    st.info(f"💡 {curr_crit_map['TC3'][tc3_val]}")

                with col_c2:
                    st.markdown("##### 4. TC4: Đồng cảm và quan hệ xã hội")
                    tc4_val = st.radio("Chọn Mức cho TC4:", options=opts, index=def_tc4-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc4_{std_eval}", horizontal=True)
                    st.info(f"💡 {curr_crit_map['TC4'][tc4_val]}")
                    
                    st.markdown("##### 5. TC5: Ảnh hưởng môi trường đến cảm xúc")
                    tc5_val = st.radio("Chọn Mức cho TC5:", options=opts, index=def_tc5-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc5_{std_eval}", horizontal=True)
                    st.info(f"💡 {curr_crit_map['TC5'][tc5_val]}")
                    
                    st.markdown("##### 6. TC6: Phản ứng khi cảm xúc được công nhận")
                    tc6_val = st.radio("Chọn Mức cho TC6:", options=opts, index=def_tc6-1, format_func=lambda x: f"Mức {x}", key=f"radio_tc6_{std_eval}", horizontal=True)
                    st.info(f"💡 {curr_crit_map['TC6'][tc6_val]}")

                peq = round((tc1_val + tc2_val + tc3_val + tc4_val + tc5_val + tc6_val) / 6.0, 2)
                group_clean = "DUY TRÌ" if peq >= 3.2 else ("CẦN CẢI THIỆN" if peq >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")
                
                st.markdown("---")
                context_input = st.text_area("Bối cảnh / Minh chứng điển hình:", value=st.session_state.get(f"ctx_{std_eval}", f"Dựa trên theo dõi tháng..."))
                conclusion_input = st.text_area("Kết luận xu hướng phát triển:", value=st.session_state.get(f"cnc_{std_eval}", f"Bé {std_eval} thuộc nhóm {group_clean}..."))
                plan_input = st.text_area("Kế hoạch tác động tiếp theo:", value=st.session_state.get(f"pln_{std_eval}", f"Tiếp tục hỗ trợ bé..."))
                
                col_save_btn, col_exp_btn = st.columns([1.5, 1.5])
                
                with col_save_btn:
                    if st.button("💾 Lưu Bảng Đánh Giá EQ Lên Google Sheets"):
                        e_df = st.session_state.evaluations_df
                        e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
                        e_s_col = "student" if "student" in e_df.columns else "Student"
                        e_term_col = "term" if "term" in e_df.columns else "Term"
                        e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
                        
                        existing_mask = (
                            (e_df[e_t_col].apply(clean_key) == clean_key(user_info['name'])) &
                            (e_df[e_s_col].apply(clean_key) == clean_key(std_eval)) &
                            (e_df[e_term_col].astype(str).str.strip() == str(term).strip()) &
                            (e_df[e_y_col].astype(str).str.strip() == str(eval_school_year).strip())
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
                    st.download_button(
                        f"📄 Xuất Phiếu Đánh Giá EQ Riêng Cho Bé {std_eval}",
                        single_export.to_csv(index=False).encode('utf-8-sig'),
                        f"Phieu_Danh_Gia_EQ_{std_eval}_{eval_date_val.strftime('%Y%m%d')}.csv", "text/csv"
                    )

        elif main_menu == "📈 4. Bảng So Sánh & Xu Hướng EQ":
            st.subheader("📈 BẢNG SO SÁNH & XÁC NHẬN XU HƯỚNG PHÁT TRIỂN EQ")
            
            t_col = "teacher_user" if "teacher_user" in st.session_state.students_df.columns else "Teacher_User"
            s_col = "student_name" if "student_name" in st.session_state.students_df.columns else "Student_Name"
            my_stds_df = filter_df_by_clean_col(st.session_state.students_df, t_col, user_key)
            my_stds = my_stds_df[s_col].tolist() if not my_stds_df.empty and s_col in my_stds_df.columns else []
            
            if not my_stds: st.warning("⚠️ Lớp bạn chưa có học sinh.")
            else:
                col_cmp_hdr1, col_cmp_hdr2, col_cmp_hdr3 = st.columns([1.5, 1.2, 1.3])
                with col_cmp_hdr1: std_comp = st.selectbox("👦/👧 Chọn học sinh cần so sánh:", my_stds)
                with col_cmp_hdr2: comp_school_year = st.selectbox("Năm học:", SCHOOL_YEAR_OPTIONS, index=1)
                with col_cmp_hdr3:
                    comp_date_val = st.date_input("🗓️ Ngày lập so sánh:", value=datetime.today())
                    comp_date_str = comp_date_val.strftime("%d/%m/%Y")
                    
                comp_type = st.radio("📌 Chọn hình thức so sánh:", ["So sánh 2 Kỳ (Kỳ 1 vs Kỳ 2)", "So sánh giữa 2 Tháng bất kỳ"], horizontal=True)
                col_cmp1, col_cmp2, col_cmp3 = st.columns(3)
                
                if "2 Kỳ" in comp_type:
                    period_1_label, period_2_label = "Kỳ 1 (Tháng 9 - 12)", "Kỳ 2 (Tháng 1 - 5)"
                else:
                    month_list = [f"Tháng {m}" for m in range(1, 13)]
                    with col_cmp1: period_1_label = st.selectbox("Đợt 1:", month_list, index=0)
                    with col_cmp2: period_2_label = st.selectbox("Đợt 2:", month_list, index=1)
                        
                with col_cmp1: score_t1 = st.number_input(f"Điểm {period_1_label}:", min_value=1.0, max_value=4.0, value=2.2, step=0.1)
                with col_cmp2: score_t2 = st.number_input(f"Điểm {period_2_label}:", min_value=1.0, max_value=4.0, value=3.0, step=0.1)
                with col_cmp3:
                    delta_score = round(score_t2 - score_t1, 2)
                    trend_tag = "TIẾN BỘ VƯỢT BẬC" if delta_score >= 0.5 else ("TIẾN BỘ" if delta_score > 0 else ("DUY TRÌ ÔN ĐỊNH" if delta_score == 0 else "CẦN LƯU Ý (THỤT LÙI)"))
                    st.metric("Biến thiên (Delta):", f"{delta_score:+.2f}", delta=trend_tag)
                
                c_input = st.text_area("Kết luận xu hướng:", value=f"Bé {std_comp} có xu hướng {trend_tag.lower()}...")
                p_input = st.text_area("Kế hoạch tác động tiếp theo:", value=f"Tiếp tục đồng hành hỗ trợ bé...")
                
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
                    st.download_button(
                        f"📄 Xuất Bảng So Sánh EQ Riêng Cho Bé {std_comp}",
                        single_export_cmp.to_csv(index=False).encode('utf-8-sig'),
                        f"Bang_So_Sanh_EQ_{std_comp}_{comp_date_val.strftime('%Y%m%d')}.csv", "text/csv"
                    )

        else:
            st.subheader("📊 BÁO CÁO TỔNG HỢP EQ VÀ XU HƯỚNG CỦA LỚP")

            with st.expander("ℹ️ Ghi chú & Hướng dẫn giải thích các trường thông tin (Chuẩn mẫu TFA)", expanded=False):
                st.markdown("""
**1. 6 Tiêu chí đánh giá EQ & Thang đo (Mức 1 = 1 điểm ➔ Mức 4 = 4 điểm):**
- **TC1:** Nhận biết cảm xúc bản thân | **TC2:** Gọi tên và diễn đạt cảm xúc | **TC3:** Điều chỉnh và kiểm soát cảm xúc
- **TC4:** Đồng cảm và quan hệ xã hội | **TC5:** Ảnh hưởng môi trường đến cảm xúc | **TC6:** Phản ứng khi cảm xúc được công nhận

**2. Công thức tính & Phân loại 3 nhóm trạng thái:**
- **Công thức:** `P_EQ = (TC1 + TC2 + TC3 + TC4 + TC5 + TC6) / 6`
- 🟢 **DUY TRÌ (3.20 – 4.00):** Phong độ ổn định, kiểm soát cảm xúc tốt. *Hướng tác động:* Tiếp tục duy trì, khuyến khích trẻ phát huy vai trò gương mẫu.
- 🟠 **CẦN CẢI THIỆN (2.00 – 3.19):** Đang phát triển, đôi lúc cần gợi mở hỗ trợ. *Hướng tác động:* Tăng cường góc bình tĩnh, phản hồi tích cực.
- 🔴 **HỖ TRỢ ĐẶC BIỆT (< 2.00):** Cần can thiệp sát sao 1-1. *Hướng tác động:* Phối hợp chặt chẽ cùng phụ huynh và chuyên gia tâm lý.

**3. Ý nghĩa các cột ở chế độ Cả năm (Theo Tháng):**
- **Tháng 9 ➔ Tháng 5:** Điểm `P_EQ` từng tháng của bé (ô **`—`** nghĩa là tháng đó chưa có đánh giá chính thức).
- **Điểm mới nhất:** Điểm `P_EQ` ở tháng gần nhất có dữ liệu. | **Biến thiên:** Chênh lệch giữa tháng mới nhất và tháng đầu tiên có dữ liệu (`+` là tiến bộ, `-` là giảm).
                """)

            col_f1, col_f2 = st.columns(2)
            with col_f1:
                rpt_year = st.selectbox("📅 Chọn Năm học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, index=3, key="gv_rpt_year")
            with col_f2:
                rpt_mode = st.selectbox(
                    "🗓️ Chọn Chế độ xem & Xuất báo cáo:",
                    ["Cả năm (So sánh từng cột theo Tháng)"] + [f"Tháng {m}" for m in range(1, 13)],
                    index=0, key="gv_rpt_mode"
                )

            t_col = "teacher" if "teacher" in st.session_state.evaluations_df.columns else "Teacher"
            df_my_eval = filter_teacher_records(st.session_state.evaluations_df, t_col, user_key, user_info['name'])

            if not df_my_eval.empty and rpt_year != "Tất cả năm học":
                y_c = "school_year" if "school_year" in df_my_eval.columns else "School_Year"
                if y_c in df_my_eval.columns:
                    df_my_eval = df_my_eval[df_my_eval[y_c].apply(lambda v: is_year_match(v, rpt_year))]

            if not df_my_eval.empty:
                s_c = "student" if "student" in df_my_eval.columns else "Student"
                df_my_eval = df_my_eval[df_my_eval[s_c].apply(clean_str_val) != ""].copy()
                df_my_eval["_peq_chk"] = [_eval_peq_row(r.to_dict()) for _, r in df_my_eval.iterrows()]
                df_my_eval = df_my_eval[df_my_eval["_peq_chk"] > 0].drop(columns=["_peq_chk"]).copy()

            s_col_r = "teacher_user" if "teacher_user" in st.session_state.students_df.columns else "Teacher_User"
            sn_col_r = "student_name" if "student_name" in st.session_state.students_df.columns else "Student_Name"
            roster_df = filter_teacher_records(st.session_state.students_df, s_col_r, user_key, user_info['name'])
            roster_list = roster_df[sn_col_r].dropna().tolist() if (not roster_df.empty and sn_col_r in roster_df.columns) else []

            lbl_y = rpt_year if rpt_year != "Tất cả năm học" else "2026 - 2027"

            if rpt_mode == "Cả năm (So sánh từng cột theo Tháng)":
                st.markdown("##### 1. Bảng Tổng Hợp Điểm EQ Theo Từng Tháng (Cả Năm)")
                pivot_df, ordered_months = build_yearly_pivot_df(df_my_eval, roster_students=roster_list)
                st.dataframe(pivot_df, use_container_width=True, hide_index=True)

                if not df_my_eval.empty:
                    df_latest = df_my_eval.copy()
                    s_c = "student" if "student" in df_latest.columns else "Student"
                    df_latest["_s_cln"] = df_latest[s_c].apply(clean_key)
                    df_latest = df_latest.drop_duplicates(subset=["_s_cln"], keep="last").drop(columns=["_s_cln"])
                    render_eq_charts(df_latest, f"LỚP {user_info.get('class_name', '')}")
            else:
                st.markdown(f"##### 1. Bảng Đánh Giá EQ 6 Tiêu Chí Của Lớp ({rpt_mode})")
                if not df_my_eval.empty:
                    target_m = extract_month_num(rpt_mode)
                    tm_c = "term" if "term" in df_my_eval.columns else "Term"
                    d_c = "eval_date" if "eval_date" in df_my_eval.columns else "Eval_Date"
                    df_my_eval = df_my_eval[df_my_eval.apply(lambda r: extract_month_num(r.get(tm_c, ""), r.get(d_c, "")) == target_m, axis=1)].copy()
                    s_c = "student" if "student" in df_my_eval.columns else "Student"
                    df_my_eval["_s_cln"] = df_my_eval[s_c].apply(clean_key)
                    df_my_eval = df_my_eval.drop_duplicates(subset=["_s_cln"], keep="last").drop(columns=["_s_cln"]).reset_index(drop=True)

                df_my_eval_export = format_evaluations_export(df_my_eval)
                st.dataframe(df_my_eval_export, use_container_width=True, hide_index=True)
                if not df_my_eval.empty:
                    render_eq_charts(df_my_eval, f"LỚP {user_info.get('class_name', '')} - {rpt_mode}")

            st.markdown("---")
            st.markdown("##### 2. Bảng Xu Hướng & So Sánh EQ Của Lớp")
            tc_col = "teacher" if "teacher" in st.session_state.comparisons_df.columns else "Teacher"
            df_my_comp = filter_teacher_records(st.session_state.comparisons_df, tc_col, user_key, user_info['name'])
            if not df_my_comp.empty and rpt_year != "Tất cả năm học":
                yc_c = "school_year" if "school_year" in df_my_comp.columns else "School_Year"
                if yc_c in df_my_comp.columns:
                    df_my_comp = df_my_comp[df_my_comp[yc_c].apply(lambda v: is_year_match(v, rpt_year))]
            if not df_my_comp.empty:
                sc_c = "student" if "student" in df_my_comp.columns else "Student"
                p1_c = "period_1" if "period_1" in df_my_comp.columns else "Period_1"
                p2_c = "period_2" if "period_2" in df_my_comp.columns else "Period_2"
                s1_c = "score_term1" if "score_term1" in df_my_comp.columns else "Score_Term1"
                s2_c = "score_term2" if "score_term2" in df_my_comp.columns else "Score_Term2"
                df_my_comp = df_my_comp[df_my_comp[sc_c].apply(clean_str_val) != ""].copy()
                if roster_list:
                    roster_keys = {clean_key(x) for x in roster_list if clean_str_val(x)}
                    df_my_comp = df_my_comp[df_my_comp[sc_c].apply(clean_key).isin(roster_keys)].copy()
                if s1_c in df_my_comp.columns and s2_c in df_my_comp.columns:
                    df_my_comp = df_my_comp[
                        (df_my_comp[s1_c].apply(lambda v: safe_float(v, 0.0)) > 0) |
                        (df_my_comp[s2_c].apply(lambda v: safe_float(v, 0.0)) > 0)
                    ].copy()

                df_my_comp["_s_cln"] = df_my_comp[sc_c].apply(clean_key)
                df_my_comp["_p1_val"] = df_my_comp[p1_c].apply(clean_str_val) if p1_c in df_my_comp.columns else ""
                df_my_comp["_p2_val"] = df_my_comp[p2_c].apply(clean_str_val) if p2_c in df_my_comp.columns else ""
                df_my_comp["_p1_cln"] = df_my_comp["_p1_val"].apply(clean_key)
                df_my_comp["_p2_cln"] = df_my_comp["_p2_val"].apply(clean_key)
                df_my_comp = df_my_comp.drop_duplicates(subset=["_s_cln", "_p1_cln", "_p2_cln"], keep="last")

                pair_labels = []
                for _, pr in df_my_comp[["_p1_val", "_p2_val"]].drop_duplicates().iterrows():
                    if pr["_p1_val"] or pr["_p2_val"]:
                        pair_labels.append(f"{pr['_p1_val']} -> {pr['_p2_val']}")
                comp_filter_opts = ["Mỗi học sinh 1 dòng mới nhất (Chuẩn sĩ số lớp)"] + pair_labels
                sel_comp_pair = st.selectbox(
                    "🔍 Chọn đợt so sánh cần xem & xuất file:",
                    comp_filter_opts,
                    index=0,
                    key="gv_rpt_comp_pair"
                )
                if sel_comp_pair != "Mỗi học sinh 1 dòng mới nhất (Chuẩn sĩ số lớp)" and " -> " in sel_comp_pair:
                    sel_p1, sel_p2 = sel_comp_pair.split(" -> ", 1)
                    df_my_comp = df_my_comp[
                        (df_my_comp["_p1_cln"] == clean_key(sel_p1)) &
                        (df_my_comp["_p2_cln"] == clean_key(sel_p2))
                    ].copy()

                df_my_comp = df_my_comp.drop_duplicates(subset=["_s_cln"], keep="last").drop(
                    columns=["_s_cln", "_p1_val", "_p2_val", "_p1_cln", "_p2_cln"]
                ).reset_index(drop=True)

            df_my_comp_export = format_comparisons_export(df_my_comp)
            st.dataframe(df_my_comp_export, use_container_width=True, hide_index=True)
            st.markdown("##### 📊 Thống Kê Biến Thiên EQ Toàn Lớp")
            st.table(calculate_class_stats(df_my_comp))

            col_dwn1, col_dwn2 = st.columns(2)
            with col_dwn1:
                if rpt_mode == "Cả năm (So sánh từng cột theo Tháng)":
                    eval_xlsx_bytes = create_styled_yearly_pivot_xlsx(
                        pivot_df, ordered_months, user_info.get('class_name', 'Lớp'),
                        user_info['name'], user_info['campus'], lbl_y
                    )
                    fn_eval = f"Bao_Cao_EQ_Ca_Nam_{user_info['name']}_{datetime.today().strftime('%Y%m%d')}.xlsx"
                else:
                    eval_xlsx_bytes = create_styled_evaluations_xlsx(
                        df_my_eval_export, user_info.get('class_name', 'Lớp'),
                        user_info['name'], user_info['campus'], rpt_mode, lbl_y
                    )
                    fn_eval = f"Bao_Cao_EQ_{rpt_mode.replace(' ', '_')}_{user_info['name']}_{datetime.today().strftime('%Y%m%d')}.xlsx"
                st.download_button(
                    "📥 Xuất Bảng Tổng Hợp EQ Lớp (.xlsx)",
                    eval_xlsx_bytes,
                    fn_eval,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="btn_dl_sec5_eval_xlsx"
                )
            with col_dwn2:
                comp_xlsx_bytes = create_styled_comparisons_xlsx(
                    df_my_comp_export, user_info.get('class_name', 'Lớp'),
                    user_info['name'], user_info['campus'], lbl_y
                )
                st.download_button(
                    "📥 Xuất Bảng Xu Hướng EQ Lớp (.xlsx)",
                    comp_xlsx_bytes,
                    f"Bang_Xu_Huong_EQ_Lop_{user_info['name']}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="btn_dl_sec5_comp_xlsx"
                )
