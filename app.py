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
    s = str(val).strip()
    if s.lower() in ["", "nan", "none", "null", "-", "—"]:
        return default

    # 1. Tự động nhận diện & khôi phục điểm bị Google Sheets đổi thành ngày (VD: 3.5 -> 2026-05-02T17:00:00.000Z)
    if "T" in s and re.match(r"^\d{4}-\d{2}-\d{2}", s):
        try:
            dt = pd.to_datetime(s, utc=True) + pd.Timedelta(hours=7)
            if 1 <= dt.day <= 4 and 1 <= dt.month <= 9:
                return float(f"{dt.day}.{dt.month}")
            return default
        except Exception:
            return default

    # 2. Chặn trường hợp chuỗi ngày dạng dd/mm/2026 hoặc mm/dd/2026
    m_date = re.match(r"^(\d{1,2})/(\d{1,2})/20\d{2}$", s)
    if m_date:
        d_p, m_p = int(m_date.group(1)), int(m_date.group(2))
        if 1 <= d_p <= 4 and 1 <= m_p <= 9:
            return float(f"{d_p}.{m_p}")
        return default

    # 3. Đọc số thập phân bình thường và chặn số năm (VD: 2025, 2026)
    s_num = s.replace(",", ".")
    m_num = re.search(r"[-+]?\d+(?:\.\d+)?", s_num)
    if m_num:
        try:
            num = float(m_num.group(0))
            if abs(num) > 100:
                return default
            return num
        except Exception:
            pass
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
        return True
    v_norm = re.sub(r"[\s\-]+", "", v_str.lower())
    t_norm = re.sub(r"[\s\-]+", "", str(target_year).lower())
    return v_norm == t_norm or t_norm in v_norm or v_norm in t_norm

def is_term_match(val_in_df, target_term):
    if not target_term or target_term in ["Tất cả kỳ/tháng", "ALL", ""]:
        return True
    v_str = clean_str_val(val_in_df)
    if not v_str:
        return False
    v_clean = clean_key(v_str)
    t_clean = clean_key(target_term)
    if v_clean == t_clean:
        return True
    m_t = re.search(r"tháng\s*0*(\d+)", str(target_term).lower())
    m_v = re.search(r"tháng\s*0*(\d+)", v_str.lower())
    if m_t and m_v:
        return int(m_t.group(1)) == int(m_v.group(1))
    return False

def is_teacher_match(val_in_df, target_teacher_user, target_teacher_name):
    if not target_teacher_name or target_teacher_name in ["Tất cả giáo viên", "ALL", ""]:
        return True
    v_str = clean_str_val(val_in_df)
    if not v_str:
        return False
    v_clean = clean_key(v_str)
    u_clean = clean_key(target_teacher_user)
    n_clean = clean_key(target_teacher_name)
    if v_clean in [u_clean, n_clean] and v_clean != "":
        return True
    if len(v_clean) >= 3 and len(n_clean) >= 3 and (v_clean in n_clean or n_clean in v_clean):
        return True
    return False

def is_student_match(val_in_df, target_student_name):
    if not target_student_name or target_student_name in ["Tất cả học sinh", "ALL", ""]:
        return True
    v_str = clean_str_val(val_in_df)
    if not v_str:
        return False
    v_clean = clean_key(v_str)
    t_clean = clean_key(target_student_name)
    if v_clean == t_clean:
        return True
    v_nob = re.sub(r"^(bé|be)\s+", "", v_str.strip().lower())
    t_nob = re.sub(r"^(bé|be)\s+", "", str(target_student_name).strip().lower())
    if clean_key(v_nob) == clean_key(t_nob):
        return True
    return False

def filter_teacher_records(df, col_name, teacher_user, teacher_name):
    if df is None or df.empty or col_name not in df.columns:
        return pd.DataFrame()
    u_cln = clean_key(teacher_user)
    n_cln = clean_key(teacher_name)
    mask = df[col_name].apply(lambda v: clean_key(v) in [u_cln, n_cln] and clean_key(v) != "")
    return df[mask].copy()

def get_eval_record_for_period(student_name, teacher_name, period_label, school_year, teacher_key=""):
    e_df = st.session_state.get("evaluations_df", pd.DataFrame())
    if e_df is None or e_df.empty:
        return None
    e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
    e_s_col = "student" if "student" in e_df.columns else "Student"
    e_term_col = "term" if "term" in e_df.columns else "Term"
    e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
    sub = e_df[
        (e_df[e_t_col].apply(lambda v: is_teacher_match(v, teacher_key, teacher_name))) &
        (e_df[e_s_col].apply(lambda v: is_student_match(v, student_name)))
    ]
    if sub.empty:
        return None
    if school_year and e_y_col in sub.columns:
        sub_y = sub[sub[e_y_col].apply(lambda v: is_year_match(v, school_year))]
        if not sub_y.empty:
            sub = sub_y
    if period_label and e_term_col in sub.columns:
        p_str = str(period_label).strip()
        if "Tháng" in p_str:
            sub_m = sub[sub[e_term_col].apply(lambda v: is_term_match(v, p_str))]
            if sub_m.empty:
                return None
            row = sub_m.iloc[-1]
        elif "Kỳ 1" in p_str:
            sub_k1 = sub[sub[e_term_col].apply(lambda v: any(is_term_match(v, f"Tháng {m}") for m in [9, 10, 11, 12, 1]) or "ky1" in clean_key(v).replace(" ", "") or "kỳ 1" in str(v).lower())]
            if sub_k1.empty:
                return None
            scores = [_eval_peq_row(r.to_dict()) for _, r in sub_k1.iterrows()]
            valid_scores = [sc for sc in scores if sc > 0]
            if not valid_scores:
                return None
            last_r = sub_k1.iloc[-1]
            return {
                "score": round(sum(valid_scores) / len(valid_scores), 2),
                "conclusion": clean_str_val(last_r.get("conclusion", last_r.get("Conclusion", ""))),
                "plan": clean_str_val(last_r.get("plan", last_r.get("Plan", ""))),
                "context": clean_str_val(last_r.get("context", last_r.get("Context", ""))),
            }
        elif "Kỳ 2" in p_str:
            sub_k2 = sub[sub[e_term_col].apply(lambda v: any(is_term_match(v, f"Tháng {m}") for m in [1, 2, 3, 4, 5]) or "ky2" in clean_key(v).replace(" ", "") or "kỳ 2" in str(v).lower())]
            if sub_k2.empty:
                return None
            scores = [_eval_peq_row(r.to_dict()) for _, r in sub_k2.iterrows()]
            valid_scores = [sc for sc in scores if sc > 0]
            if not valid_scores:
                return None
            last_r = sub_k2.iloc[-1]
            return {
                "score": round(sum(valid_scores) / len(valid_scores), 2),
                "conclusion": clean_str_val(last_r.get("conclusion", last_r.get("Conclusion", ""))),
                "plan": clean_str_val(last_r.get("plan", last_r.get("Plan", ""))),
                "context": clean_str_val(last_r.get("context", last_r.get("Context", ""))),
            }
        else:
            row = sub.iloc[-1]
    else:
        row = sub.iloc[-1]
    sc = _eval_peq_row(row.to_dict())
    return {
        "score": sc,
        "tc1": int(safe_float(row.get("tc1", 3), 3)),
        "tc2": int(safe_float(row.get("tc2", 3), 3)),
        "tc3": int(safe_float(row.get("tc3", 3), 3)),
        "tc4": int(safe_float(row.get("tc4", 3), 3)),
        "tc5": int(safe_float(row.get("tc5", 3), 3)),
        "tc6": int(safe_float(row.get("tc6", 3), 3)),
        "conclusion": clean_str_val(row.get("conclusion", row.get("Conclusion", ""))),
        "plan": clean_str_val(row.get("plan", row.get("Plan", ""))),
        "context": clean_str_val(row.get("context", row.get("Context", ""))),
    }

def get_comp_record(student_name, teacher_name, comp_type, period_1, period_2, school_year, teacher_key=""):
    c_df = st.session_state.get("comparisons_df", pd.DataFrame())
    if c_df is None or c_df.empty:
        return None
    c_t_col = "teacher" if "teacher" in c_df.columns else "Teacher"
    c_s_col = "student" if "student" in c_df.columns else "Student"
    c_type_col = "comp_type" if "comp_type" in c_df.columns else "Comp_Type"
    c_p1_col = "period_1" if "period_1" in c_df.columns else "Period_1"
    c_p2_col = "period_2" if "period_2" in c_df.columns else "Period_2"
    c_y_col = "school_year" if "school_year" in c_df.columns else "School_Year"
    sub = c_df[
        (c_df[c_t_col].apply(lambda v: is_teacher_match(v, teacher_key, teacher_name))) &
        (c_df[c_s_col].apply(lambda v: is_student_match(v, student_name))) &
        (c_df[c_p1_col].apply(clean_key) == clean_key(period_1)) &
        (c_df[c_p2_col].apply(clean_key) == clean_key(period_2))
    ]
    if sub.empty:
        return None
    if school_year and c_y_col in sub.columns:
        sub_y = sub[sub[c_y_col].apply(lambda v: is_year_match(v, school_year))]
        if not sub_y.empty:
            sub = sub_y
    if comp_type and c_type_col in sub.columns:
        sub_t = sub[sub[c_type_col].apply(clean_key) == clean_key(comp_type)]
        if not sub_t.empty:
            sub = sub_t
    row = sub.iloc[-1]
    return {
        "score_term1": safe_float(row.get("score_term1", row.get("Score_Term1", 0.0))),
        "score_term2": safe_float(row.get("score_term2", row.get("Score_Term2", 0.0))),
        "delta": safe_float(row.get("delta", row.get("Delta", 0.0))),
        "trend": clean_str_val(row.get("trend", row.get("Trend", ""))),
        "conclusion": clean_str_val(row.get("conclusion", row.get("Conclusion", ""))),
        "plan": clean_str_val(row.get("plan", row.get("Plan", ""))),
        "comp_date": clean_date_str(row.get("comp_date", row.get("Comp_Date", ""))),
    }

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
        if not eval_month:
            return True
        d_val = clean_date_str(r.get(date_col))
        if not d_val or "/" not in d_val:
            return False
        parts = d_val.split("/")
        if len(parts) >= 2:
            try:
                row_m = int(parts[1])
                digits = re.findall(r"\d+", str(eval_month))
                if digits:
                    return row_m == int(digits[0])
            except Exception:
                pass
        return False
    def match_row_year(r):
        if not eval_school_year:
            return True
        d_val = clean_date_str(r.get(date_col))
        if not d_val or "/" not in d_val:
            return True
        parts = d_val.split("/")
        if len(parts) == 3:
            try:
                row_y = int(parts[2])
                y_digits = [int(y) for y in re.findall(r"\d{4}", str(eval_school_year))]
                if len(y_digits) == 2:
                    y_start, y_end = y_digits[0], y_digits[1]
                    if int(parts[1]) >= 8 and row_y == y_start:
                        return True
                    if int(parts[1]) < 8 and row_y == y_end:
                        return True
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
        parts = d_clean.split("/")
        if len(parts) == 3:
            try:
                return (int(parts[2]), int(parts[1]), int(parts[0]))
            except Exception:
                pass
        return (0, 0, 0)

    std_logs["_sort"] = std_logs[date_col].apply(parse_sort_key)
    std_logs = std_logs.sort_values("_sort").drop(columns=["_sort"])

    emo_col = "emotions" if "emotions" in std_logs.columns else "Emotions"
    note_col = "note" if "note" in std_logs.columns else "Note"
    interv_col = "intervention" if "intervention" in std_logs.columns else "Intervention"

    absent_notes = []
    present_rows = []
    for _, row in std_logs.iterrows():
        em_txt = clean_str_val(row.get(emo_col, ""))
        nt_txt = clean_str_val(row.get(note_col, ""))
        dt_str = clean_date_str(row.get(date_col, ""))
        if "nghỉ học" in em_txt.lower() or "vắng mặt" in em_txt.lower() or "[vắng mặt]" in nt_txt.lower():
            absent_notes.append(f"• {dt_str}: {nt_txt or 'Vắng mặt'}")
        else:
            present_rows.append(row)

    if not present_rows:
        return None

    neg_emotions_count = 0
    pos_emotions_count = 0
    total_logs = len(present_rows)
    context_evidences = []
    tc5_signals, tc4_signals, tc3_signals = [], [], []

    for row in present_rows:
        emotions_text = clean_str_val(row.get(emo_col, ""))
        note = clean_str_val(row.get(note_col, ""))
        interv = clean_str_val(row.get(interv_col, ""))
        dt_str = clean_date_str(row.get(date_col, ""))

        has_neg = any(neg_e in emotions_text for neg_e in ["Buồn", "Giận", "Lo lắng", "Khóc", "Sợ"])
        has_pos = any(pos_e in emotions_text for pos_e in ["Vui", "Hào hứng", "Yêu thương", "Tự hào", "Bình tĩnh"])
        if has_neg: neg_emotions_count += 1
        if has_pos: pos_emotions_count += 1

        if "Đón trẻ" in emotions_text or "Trả trẻ" in emotions_text or "Tình huống phát sinh" in emotions_text:
            if has_neg:
                tc5_signals.append(1 if any(w in note.lower() for w in ["khóc", "ăn vạ", "la hét"]) else 2)
            else:
                tc5_signals.append(4 if any(w in note.lower() for w in ["tự giác", "chủ động", "tích cực"]) else 3)

        if "Hoạt động" in emotions_text or "Ăn" in emotions_text or "Ngủ" in emotions_text:
            if any(w in emotions_text for w in ["Yêu thương", "Tự hào"]) or any(w in note.lower() for w in ["an ủi", "chia sẻ", "nhường"]):
                tc4_signals.append(4 if any(w in note.lower() for w in ["chủ động", "hòa giải", "quan tâm"]) else 3)
            elif "Giận" in emotions_text or any(w in note.lower() for w in ["đánh", "tranh đồ"]):
                tc4_signals.append(1 if any(w in note.lower() for w in ["đánh", "cắn", "giật"]) else 2)

        if interv:
            if any(w in interv.lower() for w in ["tự dịu", "góc bình tĩnh", "nhắc nhẹ là nghe", "ngay"]):
                tc3_signals.append(4)
            elif any(w in interv.lower() for w in ["ôm", "dỗ", "nhắc"]):
                tc3_signals.append(3 if any(w in interv.lower() for w in ["ngoan", "nghe lời"]) else 2)
            elif any(w in interv.lower() for w in ["khóc lâu", "không nghe", "khó dỗ", "bùng nổ"]):
                tc3_signals.append(1)

        ev_item = f"• {dt_str}: {emotions_text}"
        if note: ev_item += f" | Bối cảnh: {note}"
        if interv: ev_item += f" | Cô hỗ trợ: {interv}"
        context_evidences.append(ev_item)

    if tc3_signals:
        auto_tc3 = round(sum(tc3_signals) / len(tc3_signals))
    else:
        auto_tc3 = 1 if neg_emotions_count > total_logs * 0.4 else (2 if neg_emotions_count > 0 else 4 if pos_emotions_count >= total_logs * 0.8 else 3)

    auto_tc1 = 1 if neg_emotions_count > total_logs * 0.5 else (2 if neg_emotions_count >= 2 else (4 if pos_emotions_count >= total_logs * 0.7 else 3))
    auto_tc2 = auto_tc1
    auto_tc4 = round(sum(tc4_signals) / len(tc4_signals)) if tc4_signals else (4 if pos_emotions_count >= total_logs * 0.8 and neg_emotions_count == 0 else (2 if neg_emotions_count > 0 else 3))
    auto_tc5 = round(sum(tc5_signals) / len(tc5_signals)) if tc5_signals else (2 if neg_emotions_count >= 2 else (4 if pos_emotions_count >= total_logs * 0.8 and neg_emotions_count == 0 else 3))
    auto_tc6 = auto_tc3

    auto_tc1 = max(1, min(4, auto_tc1))
    auto_tc2 = max(1, min(4, auto_tc2))
    auto_tc3 = max(1, min(4, auto_tc3))
    auto_tc4 = max(1, min(4, auto_tc4))
    auto_tc5 = max(1, min(4, auto_tc5))
    auto_tc6 = max(1, min(4, auto_tc6))

    auto_peq = round((auto_tc1 + auto_tc2 + auto_tc3 + auto_tc4 + auto_tc5 + auto_tc6) / 6.0, 2)
    auto_group = "DUY TRÌ" if auto_peq >= 3.2 else ("CẦN CẢI THIỆN" if auto_peq >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")

    evidence_str = "\n".join(context_evidences) if context_evidences else "Bé sinh hoạt ổn định trong tháng."
    m_lbl = f" ({eval_month})" if eval_month else ""
    abs_str = f" (vắng {len(absent_notes)} ngày)" if absent_notes else ""
    auto_context = f"Dựa trên {total_logs} ngày theo dõi hằng ngày trong tháng{m_lbl}{abs_str}:\n{evidence_str}"
    if absent_notes:
        auto_context += "\n[Ghi nhận ngày nghỉ]:\n" + "\n".join(absent_notes)

    if auto_group == "DUY TRÌ":
        auto_conclusion = f"Bé {student_name} có trí tuệ cảm xúc phát triển tích cực (PEQ={auto_peq}), thuộc nhóm DUY TRÌ. Bé tự chủ cảm xúc tốt và hòa nhập với bạn bè."
        auto_plan = "Tiếp tục phát huy năng lực tự chủ, giao vai trò hỗ trợ bạn trong các hoạt động nhóm."
    elif auto_group == "CẦN CẢI THIỆN":
        auto_conclusion = f"Bé {student_name} đang phát triển cảm xúc (PEQ={auto_peq}), thuộc nhóm CẦN CẢI THIỆN. Đã có nhận thức nhưng còn bộc phát ở một số tình huống."
        auto_plan = "Hướng dẫn bé gọi tên cảm xúc và sử dụng Góc bình tĩnh khi gặp xáo trộn."
    else:
        auto_conclusion = f"Bé {student_name} gặp nhiều khó khăn trong quản trị cảm xúc (PEQ={auto_peq}), thuộc nhóm HỖ TRỢ ĐẶC BIỆT. Cần cô đồng hành sát sao."
        auto_plan = "Thiết lập can thiệp 1-1, xoa dịu kịp thời và phối hợp chặt chẽ với phụ huynh tại nhà."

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

def get_campus_code_from_name(campus_name):
    if not campus_name or campus_name in ["Tất cả cơ sở", "ALL", ""]:
        return "ALL"
    for code, full_name in CAMPUS_MAP.items():
        if clean_key(code) == clean_key(campus_name) or clean_key(remove_accents(full_name)) == clean_key(remove_accents(campus_name)):
            return code
    return "ALL"

def get_teacher_keys_by_name(users_df, teacher_name):
    """ Trả về (teacher_username, teacher_name) để lọc chuẩn giữa students_df (lưu username) và các bảng lưu họ tên """
    if not teacher_name or teacher_name in ["Tất cả giáo viên", "ALL", ""]:
        return "", ""
    if users_df is not None and not users_df.empty:
        u_col = "username" if "username" in users_df.columns else "Username"
        n_col = "name" if "name" in users_df.columns else "Name"
        if u_col in users_df.columns and n_col in users_df.columns:
            m = users_df[users_df[n_col].apply(lambda v: is_teacher_match(v, teacher_name, teacher_name))]
            if not m.empty:
                return clean_str_val(m.iloc[0][u_col]), clean_str_val(m.iloc[0][n_col])
    return teacher_name, teacher_name

def is_campus_match(val_in_df, target_code, target_name):
    if not target_code or target_code == "ALL":
        if not target_name or target_name in ["Tất cả cơ sở", "ALL", ""]:
            return True
    v_str = clean_str_val(val_in_df)
    if not v_str:
        return False
    v_clean = clean_key(remove_accents(v_str))
    code_clean = clean_key(target_code) if target_code and target_code != "ALL" else ""
    name_clean = clean_key(remove_accents(target_name)) if target_name and target_name != "Tất cả cơ sở" else ""

    if code_clean and (v_clean == code_clean or f" {code_clean} " in f" {v_clean} "):
        return True
    if name_clean and (v_clean == name_clean or (len(v_clean) > 3 and len(name_clean) > 3 and (v_clean in name_clean or name_clean in v_clean))):
        return True
    # Check short campus keyword (e.g. "ha do", "him lam", "duong bach mai", "le van sy", "tran thi ly")
    if code_clean and code_clean.upper() in CAMPUS_MAP:
        mapped_full = clean_key(remove_accents(CAMPUS_MAP[code_clean.upper()]))
        if v_clean == mapped_full or (len(v_clean) > 3 and (v_clean in mapped_full or mapped_full in v_clean)):
            return True
    return False

def is_class_match(val_in_df, target_class):
    if not target_class or target_class in ["Tất cả các lớp", "ALL", ""]:
        return True
    v_str = clean_str_val(val_in_df)
    if not v_str:
        return False
    v_clean = clean_key(remove_accents(v_str))
    t_clean = clean_key(remove_accents(target_class))
    if v_clean == t_clean: return True
    if ('3-4' in v_clean and '3-4' in t_clean) or ('pre-school' in v_clean and 'pre-school' in t_clean) or ('preschool' in v_clean and 'pre-school' in t_clean): return True
    if ('4-5' in v_clean and '4-5' in t_clean) or ('kindergarten' in v_clean and 'kindergarten' in t_clean): return True
    if ('5-6' in v_clean and '5-6' in t_clean) or ('pre-primary' in v_clean and 'pre-primary' in t_clean) or ('preprimary' in v_clean and 'pre-primary' in t_clean): return True
    return False

def filter_records_multilevel(
    df,
    campus_code="ALL",
    campus_name="",
    class_type="Tất cả các lớp",
    school_year="Tất cả năm học",
    term_val="Tất cả kỳ/tháng",
    teacher_name="Tất cả giáo viên",
    student_name="Tất cả học sinh",
    teacher_user=""
):
    if df is None or df.empty:
        return pd.DataFrame()
    filtered = df.copy()

    # Tự động suy ra mã cơ sở nếu chỉ truyền campus_name
    eff_code = campus_code
    if (not eff_code or eff_code == "ALL") and campus_name and campus_name not in ["Tất cả cơ sở", "ALL", ""]:
        eff_code = get_campus_code_from_name(campus_name)

    if (eff_code and eff_code != "ALL") or (campus_name and campus_name not in ["Tất cả cơ sở", "ALL", ""]):
        c_col = "campus" if "campus" in filtered.columns else "Campus"
        if c_col in filtered.columns:
            filtered = filtered[filtered[c_col].apply(lambda v: is_campus_match(v, eff_code, campus_name))]

    if class_type and class_type != "Tất cả các lớp":
        cls_col = "class" if "class" in filtered.columns else "Class"
        if cls_col in filtered.columns:
            filtered = filtered[filtered[cls_col].apply(lambda v: is_class_match(v, class_type))]

    if school_year and school_year != "Tất cả năm học":
        y_col = "school_year" if "school_year" in filtered.columns else "School_Year"
        if y_col in filtered.columns:
            filtered = filtered[filtered[y_col].apply(lambda v: is_year_match(v, school_year))]

    if term_val and term_val not in ["Tất cả kỳ/tháng", "Cả năm (So sánh từng cột theo Tháng)", "ALL", ""]:
        t_col = "term" if "term" in filtered.columns else "Term"
        d_col = "eval_date" if "eval_date" in filtered.columns else ("date" if "date" in filtered.columns else None)
        if t_col in filtered.columns:
            if "Kỳ 1" in str(term_val):
                filtered = filtered[filtered[t_col].apply(lambda v: any(is_term_match(v, f"Tháng {m}") for m in [9, 10, 11, 12, 1]) or "ky1" in clean_key(v).replace(" ", "") or "kỳ 1" in str(v).lower())]
            elif "Kỳ 2" in str(term_val):
                filtered = filtered[filtered[t_col].apply(lambda v: any(is_term_match(v, f"Tháng {m}") for m in [1, 2, 3, 4, 5]) or "ky2" in clean_key(v).replace(" ", "") or "kỳ 2" in str(v).lower())]
            else:
                target_m = extract_month_num(term_val)
                if target_m is not None:
                    filtered = filtered[filtered.apply(lambda r: extract_month_num(r.get(t_col, ""), r.get(d_col, "") if d_col else None) == target_m, axis=1)]
                else:
                    filtered = filtered[filtered[t_col].apply(lambda v: is_term_match(v, term_val))]
        elif d_col and d_col in filtered.columns:
            target_m = extract_month_num(term_val)
            if target_m is not None:
                filtered = filtered[filtered[d_col].apply(lambda v: extract_month_num("", v) == target_m)]

    if teacher_name and teacher_name != "Tất cả giáo viên":
        tch_col = "teacher" if "teacher" in filtered.columns else "Teacher"
        if tch_col in filtered.columns:
            t_u = teacher_user or teacher_name
            filtered = filtered[filtered[tch_col].apply(lambda v: is_teacher_match(v, t_u, teacher_name))]

    if student_name and student_name != "Tất cả học sinh":
        std_col = "student" if "student" in filtered.columns else "Student"
        if std_col in filtered.columns:
            filtered = filtered[filtered[std_col].apply(lambda v: is_student_match(v, student_name))]

    return filtered

def synthesize_daily_logs_report(
    daily_df,
    campus_code="ALL",
    campus_name="",
    class_type="Tất cả các lớp",
    school_year="Tất cả năm học",
    term_val="Tất cả kỳ/tháng",
    teacher_name="Tất cả giáo viên",
    student_name="Tất cả học sinh",
    teacher_user=""
):
    if daily_df is None or daily_df.empty:
        return pd.DataFrame()

    filtered_d = filter_records_multilevel(
        daily_df,
        campus_code=campus_code,
        campus_name=campus_name,
        class_type=class_type,
        school_year="Tất cả năm học",
        term_val="Tất cả kỳ/tháng",
        teacher_name=teacher_name,
        student_name=student_name,
        teacher_user=teacher_user
    )

    if filtered_d.empty:
        return pd.DataFrame()

    t_col = "teacher" if "teacher" in filtered_d.columns else "Teacher"
    s_col = "student" if "student" in filtered_d.columns else "Student"
    c_col = "campus" if "campus" in filtered_d.columns else "Campus"
    cls_col = "class" if "class" in filtered_d.columns else "Class"

    eff_month = None
    if term_val and term_val not in ["Tất cả kỳ/tháng", "Cả năm (So sánh từng cột theo Tháng)", "Kỳ 1", "Kỳ 2", "ALL", ""]:
        if "Tháng" in str(term_val):
            eff_month = term_val
    eff_year = school_year if (school_year and school_year != "Tất cả năm học") else None

    unique_pairs = filtered_d[[s_col, t_col, c_col, cls_col]].drop_duplicates()

    synth_rows = []
    for _, p_row in unique_pairs.iterrows():
        std_n = clean_str_val(p_row[s_col])
        tch_n = clean_str_val(p_row[t_col])
        cmp_n = clean_str_val(p_row[c_col])
        cl_n = clean_str_val(p_row[cls_col])

        if not std_n:
            continue

        mapped = auto_map_daily_to_criteria(
            std_n, tch_n, filtered_d,
            eval_month=eff_month,
            eval_school_year=eff_year,
            teacher_key=teacher_user or tch_n
        )
        if mapped:
            synth_rows.append({
                "STT": len(synth_rows) + 1,
                "Ngày đánh giá": datetime.today().strftime("%d/%m/%Y"),
                "Tên học sinh": std_n,
                "Lớp": cl_n,
                "Cơ sở": cmp_n,
                "Giáo viên": tch_n,
                "Năm học": eff_year or "Tất cả năm học",
                "Kỳ / Tháng": eff_month or (term_val if term_val not in ["Cả năm (So sánh từng cột theo Tháng)"] else "Tổng hợp nhật ký"),
                "TC1": mapped["TC1"],
                "TC2": mapped["TC2"],
                "TC3": mapped["TC3"],
                "TC4": mapped["TC4"],
                "TC5": mapped["TC5"],
                "TC6": mapped["TC6"],
                "Điểm TB (PEQ)": f"{mapped['P_EQ']:.2f}",
                "Nhóm Trạng Thái": mapped["Group_Clean"],
                "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)": mapped["Context"],
                "Kết luận xu hướng": mapped["Conclusion"],
                "Kế hoạch tác động tiếp theo": mapped["Plan"]
            })

    return pd.DataFrame(synth_rows)

DEFAULT_USERS_DF = pd.DataFrame([
    {"username": "admin", "password": "admin123", "name": "Phòng Chuyên Môn (Toàn Hệ Thống)", "role": "super_admin", "campus_code": "ALL", "campus": "Tất cả cơ sở", "class_name": "Tất cả", "status": "active"},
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

    tc_num_cols = {}
    for tc in ["tc1", "tc2", "tc3", "tc4", "tc5", "tc6"]:
        vals = [int(round(safe_float(x, 0.0))) for x in get_series(tc)]
        tc_num_cols[tc] = vals
        export_df[tc.upper()] = [str(v) if v > 0 else "—" for v in vals]

    peq_vals = []
    grp_vals = []
    raw_peq = get_series("p_eq").tolist()
    raw_grp = get_series("group_clean").tolist()
    for i in range(len(export_df)):
        p = safe_float(raw_peq[i], 0.0)
        if p <= 0:
            tcs = [tc_num_cols[tc][i] for tc in ["tc1", "tc2", "tc3", "tc4", "tc5", "tc6"]]
            valid_tcs = [x for x in tcs if x > 0]
            if len(valid_tcs) == 6:
                p = round(sum(valid_tcs) / 6.0, 2)
        peq_vals.append(f"{p:.2f}" if p > 0 else "—")
        g = raw_grp[i]
        if not g and p > 0:
            g = "DUY TRÌ" if p >= 3.2 else ("CẦN CẢI THIỆN" if p >= 2.0 else "HỖ TRỢ ĐẶC BIỆT")
        grp_vals.append(g if g else "Chưa đánh giá")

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
    export_df["Điểm đợt 1"] = [f"{v:.2f}" if v > 0 else "—" for v in s1_vals]
    export_df["Đợt 2"] = get_series("period_2")
    s2_vals = [round(safe_float(x, 0.0), 2) for x in get_series("score_term2")]
    export_df["Điểm đợt 2"] = [f"{v:.2f}" if v > 0 else "—" for v in s2_vals]
    d_vals = []
    raw_d = get_series("delta").tolist()
    for i in range(len(export_df)):
        if s1_vals[i] > 0 and s2_vals[i] > 0:
            dv = safe_float(raw_d[i], None)
            if dv is None:
                dv = round(s2_vals[i] - s1_vals[i], 2)
            d_vals.append(f"{dv:+.2f}")
        else:
            d_vals.append("—")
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

    valid_pairs = [(a, b) for a, b in zip(s1_list, s2_list) if a > 0 and b > 0]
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

def build_yearly_pivot_df(df_eval, roster_students=None, include_meta=False):
    school_month_order = [9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8]
    student_scores = {}
    student_display_name = {}
    student_meta = {}
    found_months = set()

    if roster_students and not include_meta:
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
        c_col = "campus" if "campus" in df_eval.columns else ("Cơ sở" if "Cơ sở" in df_eval.columns else "Campus")
        cls_col = "class" if "class" in df_eval.columns else ("Lớp" if "Lớp" in df_eval.columns else "Class")
        tch_col = "teacher" if "teacher" in df_eval.columns else ("Giáo viên" if "Giáo viên" in df_eval.columns else "Teacher")

        for _, r in df_eval.iterrows():
            s_raw = clean_str_val(r.get(s_col, ""))
            if not s_raw:
                continue
            sk_base = clean_key(s_raw)
            if not sk_base:
                continue
            cmp_raw = clean_str_val(r.get(c_col, "")) if c_col in df_eval.columns else ""
            cls_raw = clean_str_val(r.get(cls_col, "")) if cls_col in df_eval.columns else ""
            tch_raw = clean_str_val(r.get(tch_col, "")) if tch_col in df_eval.columns else ""

            sk = f"{sk_base}|{clean_key(tch_raw)}|{clean_key(cmp_raw)}" if include_meta else sk_base
            if sk not in student_display_name:
                student_display_name[sk] = s_raw
                student_scores[sk] = {}
                student_meta[sk] = {"Cơ sở": cmp_raw, "Lớp": cls_raw, "Giáo viên": tch_raw}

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
    meta_cols = ["Cơ sở", "Lớp", "Giáo viên"] if include_meta else []
    cols = ["STT", "Tên học sinh"] + meta_cols + month_cols + ["Điểm mới nhất", "Biến thiên", "Trạng thái mới nhất"]

    if not student_display_name:
        return pd.DataFrame(columns=cols), ordered_months

    rows = []
    for idx, (sk, s_name) in enumerate(student_display_name.items(), start=1):
        m_map = student_scores.get(sk, {})
        row_d = {"STT": idx, "Tên học sinh": s_name}
        if include_meta:
            mt = student_meta.get(sk, {})
            row_d["Cơ sở"] = mt.get("Cơ sở", "")
            row_d["Lớp"] = mt.get("Lớp", "")
            row_d["Giáo viên"] = mt.get("Giáo viên", "")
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

def create_styled_evaluations_xlsx(df_export, class_name, teacher_name, campus_name, term_label, school_year, include_admin_cols=False):
    if not OPENPYXL_AVAILABLE:
        return df_export.to_csv(index=False).encode("utf-8-sig")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Danh_Gia_EQ"

    thin = Side(border_style="thin", color="CCCCCC")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_gold = PatternFill("solid", fgColor="FFC107")
    fill_sub = PatternFill("solid", fgColor="FFF8E1")
    fill_green = PatternFill("solid", fgColor="C8E6C9")
    fill_orange = PatternFill("solid", fgColor="FFE082")
    fill_red = PatternFill("solid", fgColor="FFCDD2")

    if include_admin_cols:
        headers = [
            "STT", "Tên học sinh", "Cơ sở", "Lớp", "Giáo viên", "Kỳ / Tháng",
            "TC1", "TC2", "TC3", "TC4", "TC5", "TC6",
            "Điểm TB (PEQ)", "Nhóm Trạng Thái",
            "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)",
            "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
        ]
        widths = [6, 22, 26, 20, 20, 15, 7, 7, 7, 7, 7, 7, 13, 18, 38, 34, 34]
        grp_col_idx = 14
        center_cols = {1, 6, 7, 8, 9, 10, 11, 12, 13, 14}
    else:
        headers = [
            "STT", "Tên học sinh", "TC1", "TC2", "TC3", "TC4", "TC5", "TC6",
            "Điểm TB (PEQ)", "Nhóm Trạng Thái",
            "Bối cảnh/Minh chứng điển hình (hành vi cụ thể)",
            "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
        ]
        widths = [6, 24, 7, 7, 7, 7, 7, 7, 13, 18, 38, 34, 34]
        grp_col_idx = 10
        center_cols = {1, 3, 4, 5, 6, 7, 8, 9, 10}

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

    total_rows_cnt = len(df_export) if (df_export is not None and not df_export.empty) else 0
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=total_cols)
    c3 = ws.cell(row=3, column=1, value=f"Cơ sở: {campus_name}  |  Lớp: {class_name}  |  Giáo viên: {teacher_name}  |  Tổng số bản ghi: {total_rows_cnt}")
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
            tc_vals = [int(round(safe_float(r.get(f"TC{k}", 0), 0))) for k in range(1, 7)]
            if include_admin_cols:
                vals = [
                    stt,
                    clean_str_val(r.get("Tên học sinh", "")),
                    clean_str_val(r.get("Cơ sở", "")),
                    clean_str_val(r.get("Lớp", "")),
                    clean_str_val(r.get("Giáo viên", "")),
                    clean_str_val(r.get("Kỳ / Tháng", "")),
                    *tc_vals,
                    round(peq_v, 2) if peq_v > 0 else "—",
                    grp_v if grp_v else "—",
                    clean_str_val(r.get("Bối cảnh/Minh chứng điển hình (hành vi cụ thể)", "")) or "—",
                    clean_str_val(r.get("Kết luận xu hướng", "")) or "—",
                    clean_str_val(r.get("Kế hoạch tác động tiếp theo", "")) or "—",
                ]
            else:
                vals = [
                    stt,
                    clean_str_val(r.get("Tên học sinh", "")),
                    *tc_vals,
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
                if ci in center_cols:
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                if ci == grp_col_idx:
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
    c2 = ws.cell(row=2, column=1, value=f"Cơ sở: {campus_name}  |  Lớp: {class_name}  |  Giáo viên: {teacher_name}  |  Sĩ số: {total_stds} học sinh")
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
                if col_n in ["Tên học sinh", "Cơ sở", "Lớp", "Giáo viên"]:
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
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
        elif col_n == "Cơ sở":
            w = 26
        elif col_n in ["Lớp", "Giáo viên"]:
            w = 20
        elif col_n == "Trạng thái mới nhất":
            w = 22
        else:
            w = 14
        ws.column_dimensions[get_column_letter(ci)].width = w

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()

def create_styled_comparisons_xlsx(df_export, class_name, teacher_name, campus_name, school_year, p1_lbl="Đợt 1", p2_lbl="Đợt 2", include_admin_cols=False):
    if not OPENPYXL_AVAILABLE:
        return df_export.to_csv(index=False).encode("utf-8-sig")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Xu_Huong_EQ"

    thin = Side(border_style="thin", color="CCCCCC")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_gold = PatternFill("solid", fgColor="FFC107")
    fill_sub = PatternFill("solid", fgColor="FFF8E1")
    fill_green = PatternFill("solid", fgColor="C8E6C9")
    fill_orange = PatternFill("solid", fgColor="FFE082")
    fill_red = PatternFill("solid", fgColor="FFCDD2")

    if include_admin_cols:
        headers = [
            "STT", "Tên học sinh", "Cơ sở", "Lớp", "Giáo viên",
            "Đợt 1", "Điểm Đợt 1", "Đợt 2", "Điểm Đợt 2",
            "Biến thiên", "Xu hướng EQ", "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
        ]
        widths = [6, 22, 26, 20, 20, 16, 12, 16, 12, 12, 22, 34, 34]
        delta_col_idx = 10
        trend_col_idx = 11
        center_cols = {1, 6, 7, 8, 9, 10, 11}
    else:
        headers = [
            "STT", "Tên học sinh", "Đợt 1", "Điểm Đợt 1", "Đợt 2", "Điểm Đợt 2",
            "Biến thiên", "Xu hướng EQ", "Kết luận xu hướng", "Kế hoạch tác động tiếp theo"
        ]
        widths = [6, 24, 16, 12, 16, 12, 12, 22, 34, 34]
        delta_col_idx = 7
        trend_col_idx = 8
        center_cols = {1, 3, 4, 5, 6, 7, 8}

    total_cols = len(headers)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    c1 = ws.cell(row=1, column=1, value=f"BẢNG XU HƯỚNG PHÁT TRIỂN EQ CỦA TRẺ (NĂM HỌC {school_year})")
    c1.font = Font(name="Arial", size=13, bold=True, color="1A1A1A")
    c1.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=total_cols)
    c2 = ws.cell(row=2, column=1, value="Bảng này so sánh kết quả giữa 2 tháng (hoặc 2 kỳ) để đưa ra nhận định về sự tiến bộ cảm xúc của từng trẻ và toàn lớp/cơ sở/hệ thống")
    c2.font = Font(name="Arial", size=9.5, italic=True, color="333333")
    c2.fill = fill_sub
    c2.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 22

    total_rows_cnt = len(df_export) if (df_export is not None and not df_export.empty) else 0
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=total_cols)
    c3 = ws.cell(row=3, column=1, value=f"Cơ sở: {campus_name}  |  Lớp: {class_name}  |  Giáo viên: {teacher_name}  |  Số bản ghi so sánh: {total_rows_cnt}")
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
            if include_admin_cols:
                vals = [
                    stt,
                    clean_str_val(r.get("Tên học sinh", "")),
                    clean_str_val(r.get("Cơ sở", "")),
                    clean_str_val(r.get("Lớp", "")),
                    clean_str_val(r.get("Giáo viên", "")),
                    clean_str_val(r.get("Đợt 1", p1_lbl)),
                    s1_v if s1_v > 0 else "—",
                    clean_str_val(r.get("Đợt 2", p2_lbl)),
                    s2_v if s2_v > 0 else "—",
                    f"{d_v:+.2f}" if (s1_v > 0 and s2_v > 0) else "—",
                    tr_v if tr_v else "—",
                    clean_str_val(r.get("Kết luận xu hướng", "")) or "—",
                    clean_str_val(r.get("Kế hoạch tác động tiếp theo", "")) or "—",
                ]
            else:
                vals = [
                    stt,
                    clean_str_val(r.get("Tên học sinh", "")),
                    clean_str_val(r.get("Đợt 1", p1_lbl)),
                    s1_v if s1_v > 0 else "—",
                    clean_str_val(r.get("Đợt 2", p2_lbl)),
                    s2_v if s2_v > 0 else "—",
                    f"{d_v:+.2f}" if (s1_v > 0 and s2_v > 0) else "—",
                    tr_v if tr_v else "—",
                    clean_str_val(r.get("Kết luận xu hướng", "")) or "—",
                    clean_str_val(r.get("Kế hoạch tác động tiếp theo", "")) or "—",
                ]
            for ci, v in enumerate(vals, start=1):
                cell = ws.cell(row=curr_row, column=ci, value=v)
                cell.font = Font(name="Arial", size=10)
                cell.border = border_all
                if ci in center_cols:
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                if ci == delta_col_idx and (s1_v > 0 and s2_v > 0):
                    if d_v > 0:
                        cell.fill = fill_green
                        cell.font = Font(name="Arial", size=10, bold=True, color="1B5E20")
                    elif d_v < 0:
                        cell.fill = fill_red
                        cell.font = Font(name="Arial", size=10, bold=True, color="B71C1C")
                elif ci == trend_col_idx:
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
    sh = ws.cell(row=curr_row, column=1, value="Thông tin phân tích tổng hợp (Tỉ lệ % các nhóm giữa Đợt 1 và Đợt 2)")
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

    for ci, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()

def format_daily_logs_export(df):
    cols = [
        "STT", "Ngày", "Tên học sinh", "Cơ sở", "Lớp", "Giáo viên",
        "Trạng thái & Cảm xúc ghi nhận", "Bối cảnh nổi bật",
        "Can thiệp / Hỗ trợ của cô", "Xu hướng & Nhận xét ngày"
    ]
    if df is None or df.empty:
        return pd.DataFrame(columns=cols)

    df_clean = df.copy()
    s_col = "student" if "student" in df_clean.columns else "Student"
    if s_col in df_clean.columns:
        df_clean = df_clean[df_clean[s_col].apply(clean_str_val) != ""].copy()
    if df_clean.empty:
        return pd.DataFrame(columns=cols)

    def get_s(c_name):
        if c_name in df_clean.columns:
            return [clean_str_val(x) for x in df_clean[c_name].values]
        return [""] * len(df_clean)

    export_df = pd.DataFrame()
    export_df["STT"] = range(1, len(df_clean) + 1)
    export_df["Ngày"] = [clean_date_str(x) for x in get_s("date")]
    export_df["Tên học sinh"] = get_s("student")
    export_df["Cơ sở"] = get_s("campus")
    export_df["Lớp"] = get_s("class")
    export_df["Giáo viên"] = get_s("teacher")
    export_df["Trạng thái & Cảm xúc ghi nhận"] = get_s("emotions")
    export_df["Bối cảnh nổi bật"] = get_s("note")
    export_df["Can thiệp / Hỗ trợ của cô"] = get_s("intervention")
    export_df["Xu hướng & Nhận xét ngày"] = get_s("summary")
    return export_df

def create_styled_daily_logs_xlsx(df_export, scope_title, filter_summary):
    if not OPENPYXL_AVAILABLE:
        return df_export.to_csv(index=False).encode("utf-8-sig")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Nhat_Ky_Cam_Xuc"

    thin = Side(border_style="thin", color="CCCCCC")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_gold = PatternFill("solid", fgColor="FFC107")
    fill_sub = PatternFill("solid", fgColor="FFF8E1")
    fill_absent = PatternFill("solid", fgColor="E3F2FD")
    fill_zebra = PatternFill("solid", fgColor="FFFDF5")

    headers = [
        "STT", "Ngày", "Tên học sinh", "Cơ sở", "Lớp", "Giáo viên",
        "Trạng thái & Cảm xúc ghi nhận", "Bối cảnh nổi bật",
        "Can thiệp / Hỗ trợ của cô", "Xu hướng & Nhận xét ngày"
    ]
    total_cols = len(headers)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    c1 = ws.cell(row=1, column=1, value=f"NHẬT KÝ THEO DÕI CẢM XÚC HẰNG NGÀY — {scope_title.upper()}")
    c1.font = Font(name="Arial", size=13, bold=True, color="1A1A1A")
    c1.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=total_cols)
    c2 = ws.cell(row=2, column=1, value=f"{filter_summary}  |  Tổng số bản ghi: {len(df_export) if df_export is not None else 0}")
    c2.font = Font(name="Arial", size=10, bold=True, color="333333")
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
    if df_export is not None and not df_export.empty:
        for idx_r, (_, r) in enumerate(df_export.iterrows(), start=1):
            emo_val = clean_str_val(r.get("Trạng thái & Cảm xúc ghi nhận", ""))
            is_abs = ("nghỉ học" in emo_val.lower()) or ("vắng mặt" in emo_val.lower())
            vals = [
                idx_r,
                clean_str_val(r.get("Ngày", "")),
                clean_str_val(r.get("Tên học sinh", "")),
                clean_str_val(r.get("Cơ sở", "")),
                clean_str_val(r.get("Lớp", "")),
                clean_str_val(r.get("Giáo viên", "")),
                emo_val or "—",
                clean_str_val(r.get("Bối cảnh nổi bật", "")) or "—",
                clean_str_val(r.get("Can thiệp / Hỗ trợ của cô", "")) or "—",
                clean_str_val(r.get("Xu hướng & Nhận xét ngày", "")) or "—",
            ]
            for ci, v in enumerate(vals, start=1):
                cell = ws.cell(row=curr_row, column=ci, value=v)
                cell.font = Font(name="Arial", size=10, italic=is_abs, color="0D47A1" if is_abs else "1A1A1A")
                cell.border = border_all
                if is_abs:
                    cell.fill = fill_absent
                elif idx_r % 2 == 0:
                    cell.fill = fill_zebra
                if ci in [1, 2]:
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            ws.row_dimensions[curr_row].height = 34
            curr_row += 1

    widths = [6, 13, 22, 24, 20, 20, 40, 30, 30, 34]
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
                <span class="campus-badge">🏢 TFA Dương Bạch Mai (Phường Chánh Hưng, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Him Lam (Phường Tân Hưng, TP.HCM)</span>
                <span class="campus-badge">🏢 TFA Trần Thị Lý (Phường Hòa Cường, Đà Nẵng)</span>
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
        st.sidebar.error("👑 **Vai trò:** Phòng Chuyên Môn Hệ Thống")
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
        main_menu = st.sidebar.radio("DANH MỤC CHUYÊN MÔN HỆ THỐNG:", [
            "👑 1. Tạo & Quản lý Tài khoản BGH",
            "📊 2. Báo cáo EQ Toàn Hệ Thống",
            "📈 3. Bảng So Sánh & Xu Hướng EQ",
            "📝 4. Nhật ký Cảm xúc Toàn Trường"
        ])

        if main_menu == "👑 1. Tạo & Quản lý Tài khoản BGH":
            st.subheader("👑 TẠO & QUẢN LÝ TÀI KHOẢN BGH CƠ SỞ")
            with st.form(key="form_create_bgh", clear_on_submit=True):
                col1, col2 = st.columns(2)
                with col1:
                    BGH_code = st.selectbox(
                        "Chọn Cơ sở quản lý:",
                        list(CAMPUS_MAP.keys()),
                        format_func=lambda x: f"{x} - {CAMPUS_MAP[x]}"
                    )
                with col2:
                    BGH_name = st.text_input("Tên đại diện BGH:", value=f"BGH {CAMPUS_MAP[BGH_code]}").strip()
                col3, col4 = st.columns(2)
                with col3:
                    BGH_u = st.text_input("Tên đăng nhập BGH:", value=f"BGH{BGH_code}").strip()
                with col4:
                    BGH_p = st.text_input("Mật khẩu BGH:", value="123456").strip()
                btn_bgh = st.form_submit_button("➕ Tạo Tài Khoản BGH (Nhấn Enter)")

                if btn_bgh:
                    clean_bgh_u = clean_key(BGH_u)
                    if not clean_bgh_u:
                        st.warning("⚠️ Vui lòng nhập Tên đăng nhập BGH!")
                    elif clean_bgh_u in users_dict:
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
            st.markdown("##### 📋 Danh Sách & Quản Lý Tài Khoản Toàn Hệ Thống")
            role_filter_sa = st.radio(
                "🔍 Lọc nhanh tài khoản theo vai trò:",
                ["BGH Cơ sở (campus_admin)", "Giáo viên (teacher)", "Tất cả tài khoản"],
                horizontal=True,
                key="sa_role_filter"
            )

            u_df_all = st.session_state.users_df
            col_role_u = "role" if "role" in u_df_all.columns else "Role"
            if role_filter_sa.startswith("BGH"):
                view_u_df = u_df_all[u_df_all[col_role_u].apply(clean_key) == "campus_admin"]
            elif role_filter_sa.startswith("Giáo viên"):
                view_u_df = u_df_all[u_df_all[col_role_u].apply(clean_key) == "teacher"]
            else:
                view_u_df = u_df_all

            if not view_u_df.empty:
                for idx in view_u_df.index.tolist():
                    row = st.session_state.users_df.loc[idx]
                    u_username = clean_str_val(row.get("username", row.get("Username", "")))
                    u_name = clean_str_val(row.get("name", row.get("Name", "")))
                    u_role = clean_key(row.get("role", row.get("Role", "teacher")))
                    u_code = clean_str_val(row.get("campus_code", row.get("Campus_Code", "")))
                    u_campus = clean_str_val(row.get("campus", row.get("Campus", "")))
                    u_class = clean_str_val(row.get("class_name", row.get("Class_Name", "")))
                    u_status = clean_str_val(row.get("status", row.get("Status", "active")))
                    status_badge = "🟢 Hoạt động" if clean_key(u_status) == "active" else "🔴 Đã khóa"
                    role_icon = "👑" if u_role == "super_admin" else ("🏫" if u_role == "campus_admin" else "👩‍🏫")

                    c_u1, c_u2, c_u3, c_u4 = st.columns([2.8, 0.9, 1.0, 0.9])
                    with c_u1:
                        st.write(f"{role_icon} **{u_name}** | TK: `{u_username}` | CS: `{u_code or u_campus}` | Lớp: `{u_class}` | {status_badge}")
                    with c_u2:
                        if st.button("✏️ Sửa", key=f"sa_edit_u_{idx}"):
                            st.session_state[f"sa_editing_u_{idx}"] = not st.session_state.get(f"sa_editing_u_{idx}", False)
                    with c_u3:
                        if u_role != "super_admin":
                            toggle_txt = "🔒 Khóa" if clean_key(u_status) == "active" else "🔓 Mở khóa"
                            if st.button(toggle_txt, key=f"sa_toggle_u_{idx}"):
                                new_st = "inactive" if clean_key(u_status) == "active" else "active"
                                st.session_state.users_df.loc[idx, "status"] = new_st
                                if save_sheet_to_gas("Users", st.session_state.users_df):
                                    st.success(f"Đã chuyển trạng thái TK **{u_username}** sang `{new_st}`!")
                                    st.rerun()
                    with c_u4:
                        if u_role != "super_admin":
                            if st.button("🗑️ Xóa", key=f"sa_del_u_{idx}"):
                                st.session_state.users_df = st.session_state.users_df.drop(idx).reset_index(drop=True)
                                if save_sheet_to_gas("Users", st.session_state.users_df):
                                    st.success(f"Đã xóa tài khoản **{u_username}**!")
                                    st.rerun()

                    if st.session_state.get(f"sa_editing_u_{idx}", False):
                        with st.form(key=f"sa_form_edit_u_{idx}"):
                            st.markdown(f"**Chỉnh sửa tài khoản: `{u_username}`**")
                            ce1, ce2, ce3 = st.columns(3)
                            with ce1:
                                new_u_name = st.text_input("Họ tên / Tên hiển thị:", value=u_name)
                            with ce2:
                                new_u_pass = st.text_input("Mật khẩu mới:", value=clean_str_val(row.get("password", row.get("Password", "123456"))))
                            with ce3:
                                if u_role == "campus_admin":
                                    code_keys = list(CAMPUS_MAP.keys())
                                    cur_c_idx = code_keys.index(u_code) if u_code in code_keys else 0
                                    new_u_code = st.selectbox("Cơ sở quản lý:", code_keys, index=cur_c_idx, format_func=lambda x: f"{x} - {CAMPUS_MAP[x]}")
                                    new_u_class = "Tất cả"
                                elif u_role == "teacher":
                                    new_u_code = u_code
                                    new_u_class = st.selectbox("Khối Lớp:", TFA_CLASSES, index=TFA_CLASSES.index(u_class) if u_class in TFA_CLASSES else 0)
                                else:
                                    new_u_code = u_code
                                    new_u_class = u_class
                            if st.form_submit_button("💾 Lưu Thay Đổi"):
                                st.session_state.users_df.loc[idx, "name"] = new_u_name.strip()
                                st.session_state.users_df.loc[idx, "password"] = new_u_pass.strip()
                                if u_role == "campus_admin":
                                    st.session_state.users_df.loc[idx, "campus_code"] = new_u_code
                                    st.session_state.users_df.loc[idx, "campus"] = CAMPUS_MAP[new_u_code]
                                elif u_role == "teacher":
                                    st.session_state.users_df.loc[idx, "class_name"] = new_u_class
                                if save_sheet_to_gas("Users", st.session_state.users_df):
                                    st.session_state[f"sa_editing_u_{idx}"] = False
                                    st.success(f"🎉 Đã cập nhật tài khoản `{u_username}`!")
                                    st.rerun()
                    st.markdown("<hr style='margin: 4px 0;'>", unsafe_allow_html=True)
            else:
                st.info("Chưa có tài khoản nào thuộc nhóm đã chọn.")

        elif main_menu == "📊 2. Báo cáo EQ Toàn Hệ Thống":
            st.subheader("📊 BÁO CÁO TỔNG HỢP EQ TOÀN HỆ THỐNG")

            with st.expander("ℹ️ Ghi chú & Hướng dẫn giải thích công thức phân loại (Chuẩn mẫu TFA)", expanded=False):
                st.markdown("""
- **Công thức:** `P_EQ = (TC1 + TC2 + TC3 + TC4 + TC5 + TC6) / 6` (Thang đo Mức 1 -> Mức 4)
- 🟢 **DUY TRÌ (3.20 – 4.00)** | 🟠 **CẦN CẢI THIỆN (2.00 – 3.19)** | 🔴 **HỖ TRỢ ĐẶC BIỆT (< 2.00)**
- Tất cả báo cáo tải xuống đều xuất định dạng **Excel (`.xlsx`) chuẩn màu sắc & bố cục TFA**.
                """)

            st.markdown("##### 🔍 Bộ Lọc Dữ Liệu Báo Cáo Chuyên Sâu 6 Cấp (Toàn Trường)")
            c1, c2, c3 = st.columns(3)
            with c1:
                sa_sel_campus = st.selectbox("1. Chọn Cơ sở:", ["Tất cả cơ sở"] + list(CAMPUS_MAP.values()), key="sa_eval_campus")
                sa_campus_code = get_campus_code_from_name(sa_sel_campus)
            with c2:
                sa_sel_class = st.selectbox("2. Chọn Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="sa_eval_class")
            with c3:
                sa_sel_year = st.selectbox("3. Chọn Năm Học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="sa_eval_year")

            c4, c5, c6 = st.columns(3)
            with c4:
                month_list = [f"Tháng {m}" for m in range(1, 13)] + ["Kỳ 1", "Kỳ 2"]
                sa_sel_term = st.selectbox(
                    "4. Chế độ xem / Kỳ-Tháng:",
                    ["Cả năm (So sánh từng cột theo Tháng)", "Tất cả kỳ/tháng"] + month_list,
                    key="sa_eval_term"
                )

            with c5:
                u_df = st.session_state.users_df
                if not u_df.empty and "role" in u_df.columns:
                    t_mask = u_df["role"].apply(clean_key) == "teacher"
                    if sa_sel_campus != "Tất cả cơ sở":
                        t_mask = t_mask & u_df["campus"].apply(lambda v: is_campus_match(v, sa_campus_code, sa_sel_campus))
                    if sa_sel_class != "Tất cả các lớp":
                        t_mask = t_mask & u_df["class_name"].apply(lambda v: is_class_match(v, sa_sel_class))
                    avail_teachers = u_df[t_mask]["name"].dropna().unique().tolist()
                else:
                    avail_teachers = []
                sa_sel_teacher = st.selectbox("5. Chọn Giáo Viên:", ["Tất cả giáo viên"] + avail_teachers, key="sa_eval_teacher")
                sa_tch_user, sa_tch_name = get_teacher_keys_by_name(st.session_state.users_df, sa_sel_teacher)

            with c6:
                s_df = st.session_state.students_df
                if not s_df.empty:
                    if sa_sel_teacher != "Tất cả giáo viên":
                        s_df_f = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, sa_tch_user, sa_tch_name))]
                    elif sa_sel_campus != "Tất cả cơ sở" and not u_df.empty:
                        valid_t_users = [clean_key(u) for u in u_df[t_mask]["username"].dropna().tolist()]
                        s_df_f = s_df[s_df["teacher_user"].apply(lambda v: clean_key(v) in valid_t_users)]
                    else:
                        s_df_f = s_df
                    avail_students = s_df_f["student_name"].dropna().unique().tolist()
                else:
                    avail_students = []
                sa_sel_student = st.selectbox("6. Chọn Học Sinh:", ["Tất cả học sinh"] + avail_students, key="sa_eval_student")

            st.markdown("---")
            sa_year_lbl = sa_sel_year if sa_sel_year != "Tất cả năm học" else "Tất cả năm học"
            sa_file_tag = sa_campus_code if sa_campus_code != "ALL" else "ToanHeThong"

            tab1, tab2 = st.tabs([
                "📊 1. Báo Cáo Đánh Giá EQ (Đã Lưu)",
                "⚡ 2. TỰ ĐỘNG XUẤT BÁO CÁO EQ TỪ NHẬT KÝ HẰNG NGÀY (DAILY LOGS)"
            ])

            with tab1:
                df_eval_raw = st.session_state.evaluations_df
                df_filtered = filter_records_multilevel(
                    df_eval_raw,
                    campus_code=sa_campus_code,
                    campus_name=sa_sel_campus,
                    class_type=sa_sel_class,
                    school_year=sa_sel_year,
                    term_val=sa_sel_term,
                    teacher_name=sa_sel_teacher,
                    student_name=sa_sel_student,
                    teacher_user=sa_tch_user
                )

                if not df_filtered.empty:
                    s_c_sa = "student" if "student" in df_filtered.columns else "Student"
                    df_filtered = df_filtered[df_filtered[s_c_sa].apply(clean_str_val) != ""].copy()
                    df_filtered["_peq_chk"] = [_eval_peq_row(r.to_dict()) for _, r in df_filtered.iterrows()]
                    df_filtered = df_filtered[df_filtered["_peq_chk"] > 0].drop(columns=["_peq_chk"]).copy()

                if sa_sel_term == "Cả năm (So sánh từng cột theo Tháng)":
                    st.markdown("##### 📅 Bảng Tổng Hợp Điểm EQ Theo Từng Tháng (Cả Năm — Toàn Hệ Thống)")
                    sa_pivot_df, sa_ord_months = build_yearly_pivot_df(df_filtered, include_meta=True)
                    st.dataframe(sa_pivot_df, use_container_width=True, hide_index=True)

                    if not df_filtered.empty:
                        df_latest_sa = df_filtered.copy()
                        s_c_sa = "student" if "student" in df_latest_sa.columns else "Student"
                        t_c_sa = "teacher" if "teacher" in df_latest_sa.columns else "Teacher"
                        df_latest_sa["_k"] = df_latest_sa[s_c_sa].apply(clean_key) + "|" + df_latest_sa[t_c_sa].apply(clean_key)
                        df_latest_sa = df_latest_sa.drop_duplicates(subset=["_k"], keep="last").drop(columns=["_k"])
                        render_eq_charts(df_latest_sa, f"({sa_sel_campus})")
                    else:
                        st.info("ℹ️ Không tìm thấy dữ liệu đánh giá EQ phù hợp với bộ lọc đã chọn.")

                    sa_pivot_xlsx = create_styled_yearly_pivot_xlsx(
                        sa_pivot_df, sa_ord_months, sa_sel_class, sa_sel_teacher, sa_sel_campus, sa_year_lbl
                    )
                    st.download_button(
                        "📥 Xuất Báo Cáo EQ Cả Năm Chuẩn Mẫu TFA (.xlsx)",
                        sa_pivot_xlsx,
                        f"Bao_Cao_EQ_Ca_Nam_{sa_file_tag}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="sa_pivot_download_btn"
                    )
                else:
                    df_export = format_evaluations_export(df_filtered)
                    st.dataframe(df_export, use_container_width=True, hide_index=True)

                    if not df_filtered.empty:
                        render_eq_charts(df_filtered, f"({sa_sel_campus} - {sa_sel_term})")
                    else:
                        st.info("ℹ️ Không tìm thấy đánh giá EQ 6 tiêu chí phù hợp với bộ lọc đã chọn.")

                    sa_eval_xlsx = create_styled_evaluations_xlsx(
                        df_export, sa_sel_class, sa_sel_teacher, sa_sel_campus,
                        sa_sel_term, sa_year_lbl, include_admin_cols=True
                    )
                    st.download_button(
                        "📥 Xuất Báo Cáo Đánh Giá EQ 6 Tiêu Chí Chuẩn Mẫu TFA (.xlsx)",
                        sa_eval_xlsx,
                        f"Bao_Cao_EQ_{sa_file_tag}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="sa_eval_download_btn"
                    )

            with tab2:
                st.markdown("##### ⚡ Tự Động Gom Nhật Ký Cảm Xúc Hằng Ngày & Tổng Hợp Báo Cáo (1-Click)")
                st.caption("Phòng chuyên môn có thể chủ động xuất báo cáo ngay bất kỳ lúc nào từ dữ liệu Nhật ký ngày của trẻ (lọc đúng theo Cơ sở, Lớp, Năm học, Tháng, Giáo viên, Học sinh đã chọn ở trên).")

                df_synth = synthesize_daily_logs_report(
                    st.session_state.daily_logs_df,
                    campus_code=sa_campus_code,
                    campus_name=sa_sel_campus,
                    class_type=sa_sel_class,
                    school_year=sa_sel_year,
                    term_val=sa_sel_term,
                    teacher_name=sa_sel_teacher,
                    student_name=sa_sel_student,
                    teacher_user=sa_tch_user
                )

                if not df_synth.empty:
                    st.dataframe(df_synth, use_container_width=True, hide_index=True)
                    render_eq_charts(df_synth, "(Tổng Hợp Tự Động Từ Nhật Ký)")
                    sa_synth_xlsx = create_styled_evaluations_xlsx(
                        df_synth, sa_sel_class, sa_sel_teacher, sa_sel_campus,
                        f"Tự động từ Nhật ký - {sa_sel_term}", sa_year_lbl, include_admin_cols=True
                    )
                    st.download_button(
                        "📥 Xuất Báo Cáo EQ Tự Động Từ Nhật Ký Chuẩn Mẫu TFA (.xlsx)",
                        sa_synth_xlsx,
                        f"Bao_Cao_EQ_Tu_Dong_{sa_file_tag}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="sa_dl_download_btn"
                    )
                else:
                    st.info("ℹ️ Chưa ghi nhận Nhật ký cảm xúc hằng ngày nào phù hợp với bộ lọc đã chọn.")

        elif main_menu == "📈 3. Bảng So Sánh & Xu Hướng EQ":
            st.subheader("📈 BẢNG SO SÁNH & XU HƯỚNG PHÁT TRIỂN EQ TOÀN TRƯỜNG")

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                sa_cmp_campus = st.selectbox("1. Cơ sở:", ["Tất cả cơ sở"] + list(CAMPUS_MAP.values()), key="sa_cmp_campus")
                sa_cmp_code = get_campus_code_from_name(sa_cmp_campus)
            with c2:
                sa_cmp_class = st.selectbox("2. Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="sa_cmp_class")
            with c3:
                sa_cmp_year = st.selectbox("3. Năm học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="sa_cmp_year")
            with c4:
                u_df = st.session_state.users_df
                if not u_df.empty and "role" in u_df.columns:
                    tm = u_df["role"].apply(clean_key) == "teacher"
                    if sa_cmp_campus != "Tất cả cơ sở":
                        tm = tm & u_df["campus"].apply(lambda v: is_campus_match(v, sa_cmp_code, sa_cmp_campus))
                    if sa_cmp_class != "Tất cả các lớp":
                        tm = tm & u_df["class_name"].apply(lambda v: is_class_match(v, sa_cmp_class))
                    cmp_teachers = u_df[tm]["name"].dropna().unique().tolist()
                else:
                    cmp_teachers = []
                sa_cmp_teacher = st.selectbox("4. Giáo viên:", ["Tất cả giáo viên"] + cmp_teachers, key="sa_cmp_teacher")
                sa_cmp_tuser, _ = get_teacher_keys_by_name(st.session_state.users_df, sa_cmp_teacher)

            df_comp_filtered = filter_records_multilevel(
                st.session_state.comparisons_df,
                campus_code=sa_cmp_code,
                campus_name=sa_cmp_campus,
                class_type=sa_cmp_class,
                school_year=sa_cmp_year,
                teacher_name=sa_cmp_teacher,
                teacher_user=sa_cmp_tuser
            )

            pair_opts_sa = []
            if not df_comp_filtered.empty:
                p1_c = "period_1" if "period_1" in df_comp_filtered.columns else "Period_1"
                p2_c = "period_2" if "period_2" in df_comp_filtered.columns else "Period_2"
                df_comp_filtered = df_comp_filtered.copy()
                df_comp_filtered["_pair_lbl"] = df_comp_filtered.apply(
                    lambda r: f"{clean_str_val(r.get(p1_c, 'Đợt 1'))} -> {clean_str_val(r.get(p2_c, 'Đợt 2'))}",
                    axis=1
                )
                for lb in df_comp_filtered["_pair_lbl"].tolist():
                    if lb not in pair_opts_sa:
                        pair_opts_sa.append(lb)

            sel_pair_sa = st.selectbox("🔍 Lọc theo Đợt so sánh:", ["Tất cả đợt so sánh"] + pair_opts_sa, key="sa_cmp_pair")
            if sel_pair_sa != "Tất cả đợt so sánh" and not df_comp_filtered.empty:
                df_comp_filtered = df_comp_filtered[df_comp_filtered["_pair_lbl"] == sel_pair_sa].copy()

            df_comp_export = format_comparisons_export(df_comp_filtered)
            st.dataframe(df_comp_export, use_container_width=True, hide_index=True)

            st.markdown("##### 📊 Bảng Thống Kê Chỉ Số Biến Thiên (Tỉ lệ % các nhóm)")
            st.table(calculate_class_stats(df_comp_filtered))

            sa_cmp_tag = sa_cmp_code if sa_cmp_code != "ALL" else "ToanHeThong"
            sa_cmp_xlsx = create_styled_comparisons_xlsx(
                df_comp_export, sa_cmp_class, sa_cmp_teacher, sa_cmp_campus,
                sa_cmp_year, include_admin_cols=True
            )
            st.download_button(
                "📥 Xuất Bảng Xu Hướng EQ Chuẩn Mẫu TFA (.xlsx)",
                sa_cmp_xlsx,
                f"Bang_Xu_Huong_EQ_{sa_cmp_tag}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="sa_cmp_download_btn"
            )

        else:
            st.subheader("📝 NHẬT KÝ CẢM XÚC TOÀN HỆ THỐNG")

            c1, c2, c3 = st.columns(3)
            with c1:
                sa_dl_campus = st.selectbox("1. Cơ sở:", ["Tất cả cơ sở"] + list(CAMPUS_MAP.values()), key="sa_dl_campus")
                sa_dl_code = get_campus_code_from_name(sa_dl_campus)
            with c2:
                sa_dl_class = st.selectbox("2. Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="sa_dl_class")
            with c3:
                sa_dl_month = st.selectbox("3. Tháng:", ["Tất cả kỳ/tháng"] + [f"Tháng {m}" for m in range(1, 13)], key="sa_dl_month")

            c4, c5 = st.columns(2)
            with c4:
                u_df = st.session_state.users_df
                if not u_df.empty and "role" in u_df.columns:
                    tm = u_df["role"].apply(clean_key) == "teacher"
                    if sa_dl_campus != "Tất cả cơ sở":
                        tm = tm & u_df["campus"].apply(lambda v: is_campus_match(v, sa_dl_code, sa_dl_campus))
                    if sa_dl_class != "Tất cả các lớp":
                        tm = tm & u_df["class_name"].apply(lambda v: is_class_match(v, sa_dl_class))
                    dl_teachers = u_df[tm]["name"].dropna().unique().tolist()
                else:
                    dl_teachers = []
                sa_dl_teacher = st.selectbox("4. Giáo viên:", ["Tất cả giáo viên"] + dl_teachers, key="sa_dl_teacher")
                sa_dl_tuser, sa_dl_tname = get_teacher_keys_by_name(st.session_state.users_df, sa_dl_teacher)
            with c5:
                s_df = st.session_state.students_df
                if not s_df.empty:
                    if sa_dl_teacher != "Tất cả giáo viên":
                        s_dl_f = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, sa_dl_tuser, sa_dl_tname))]
                    else:
                        s_dl_f = s_df
                    dl_students = s_dl_f["student_name"].dropna().unique().tolist()
                else:
                    dl_students = []
                sa_dl_student = st.selectbox("5. Học sinh:", ["Tất cả học sinh"] + dl_students, key="sa_dl_student")

            df_dl_filtered = filter_records_multilevel(
                st.session_state.daily_logs_df,
                campus_code=sa_dl_code,
                campus_name=sa_dl_campus,
                class_type=sa_dl_class,
                term_val=sa_dl_month,
                teacher_name=sa_dl_teacher,
                student_name=sa_dl_student,
                teacher_user=sa_dl_tuser
            )

            df_dl_export = format_daily_logs_export(df_dl_filtered)
            st.dataframe(df_dl_export, use_container_width=True, hide_index=True)

            sa_dl_tag = sa_dl_code if sa_dl_code != "ALL" else "ToanHeThong"
            sa_dl_xlsx = create_styled_daily_logs_xlsx(
                df_dl_export,
                f"HỆ THỐNG TFA ({sa_dl_campus})",
                f"Khối lớp: {sa_dl_class} | Giáo viên: {sa_dl_teacher} | Tháng: {sa_dl_month}"
            )
            st.download_button(
                "📥 Xuất Nhật Ký Cảm Xúc Chuẩn Mẫu TFA (.xlsx)",
                sa_dl_xlsx,
                f"Nhat_Ky_Cam_Xuc_{sa_dl_tag}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="sa_dl_log_download_btn"
            )

    # =========================================================================
    # VAI TRÒ 2: BGH TỪNG CƠ SỞ (CAMPUS ADMIN)
    # =========================================================================
    elif role == "campus_admin":
        my_campus = user_info['campus']
        my_code = user_info['campus_code']
        main_menu = st.sidebar.radio(f"DANH MỤC BGH ({my_code}):", [
            f"🏫 1. Tạo & Quản lý Giáo viên ({my_code})",
            f"📊 2. Báo cáo EQ Cơ sở ({my_code})",
            f"📈 3. Bảng So Sánh Xu Hướng ({my_code})",
            f"📝 4. Nhật ký Cảm xúc Cơ sở ({my_code})"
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

            with st.expander("ℹ️ Ghi chú & Hướng dẫn giải thích công thức phân loại (Chuẩn mẫu TFA)", expanded=False):
                st.markdown("""
- **Công thức:** `P_EQ = (TC1 + TC2 + TC3 + TC4 + TC5 + TC6) / 6` (Thang đo Mức 1 -> Mức 4)
- 🟢 **DUY TRÌ (3.20 – 4.00)** | 🟠 **CẦN CẢI THIỆN (2.00 – 3.19)** | 🔴 **HỖ TRỢ ĐẶC BIỆT (< 2.00)**
- Tất cả báo cáo tải xuống đều xuất định dạng **Excel (`.xlsx`) chuẩn màu sắc & bố cục TFA**.
                """)

            st.markdown(f"##### 🔍 Bộ Lọc Dữ Liệu Báo Cáo Cơ Sở {my_code}")
            c1, c2, c3 = st.columns(3)
            with c1: st.info(f"🏢 **Cơ sở:** {my_campus}")
            with c2: ca_sel_class = st.selectbox("1. Chọn Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="ca_eval_class")
            with c3: ca_sel_year = st.selectbox("2. Chọn Năm Học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="ca_eval_year")

            c4, c5, c6 = st.columns(3)
            with c4:
                month_list = [f"Tháng {m}" for m in range(1, 13)] + ["Kỳ 1", "Kỳ 2"]
                ca_sel_term = st.selectbox(
                    "3. Chế độ xem / Kỳ-Tháng:",
                    ["Cả năm (So sánh từng cột theo Tháng)", "Tất cả kỳ/tháng"] + month_list,
                    key="ca_eval_term"
                )

            with c5:
                u_df = st.session_state.users_df
                if not u_df.empty and "role" in u_df.columns:
                    t_mask = (u_df["role"].apply(clean_key) == "teacher") & u_df["campus"].apply(lambda v: is_campus_match(v, my_code, my_campus))
                    if ca_sel_class != "Tất cả các lớp":
                        t_mask = t_mask & u_df["class_name"].apply(lambda v: is_class_match(v, ca_sel_class))
                    avail_teachers = u_df[t_mask]["name"].dropna().unique().tolist()
                    campus_t_users = [clean_key(u) for u in u_df[t_mask]["username"].dropna().tolist()]
                else:
                    avail_teachers = []
                    campus_t_users = []
                ca_sel_teacher = st.selectbox("4. Chọn Giáo Viên:", ["Tất cả giáo viên"] + avail_teachers, key="ca_eval_teacher")
                ca_tch_user, ca_tch_name = get_teacher_keys_by_name(st.session_state.users_df, ca_sel_teacher)

            with c6:
                s_df = st.session_state.students_df
                if not s_df.empty:
                    if ca_sel_teacher != "Tất cả giáo viên":
                        s_df_f = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, ca_tch_user, ca_tch_name))]
                    elif campus_t_users:
                        s_df_f = s_df[s_df["teacher_user"].apply(lambda v: clean_key(v) in campus_t_users)]
                    else:
                        s_df_f = pd.DataFrame()
                    avail_students = s_df_f["student_name"].dropna().unique().tolist() if not s_df_f.empty else []
                else:
                    avail_students = []
                ca_sel_student = st.selectbox("5. Chọn Học Sinh:", ["Tất cả học sinh"] + avail_students, key="ca_eval_student")

            st.markdown("---")
            ca_year_lbl = ca_sel_year if ca_sel_year != "Tất cả năm học" else "Tất cả năm học"

            tab1, tab2 = st.tabs([
                "📊 1. Báo Cáo Đánh Giá EQ Cơ Sở (Đã Lưu)",
                "⚡ 2. TỰ ĐỘNG XUẤT BÁO CÁO EQ TỪ NHẬT KÝ HẰNG NGÀY (DAILY LOGS)"
            ])

            with tab1:
                df_eval_raw = st.session_state.evaluations_df
                df_filtered = filter_records_multilevel(
                    df_eval_raw,
                    campus_code=my_code,
                    campus_name=my_campus,
                    class_type=ca_sel_class,
                    school_year=ca_sel_year,
                    term_val=ca_sel_term,
                    teacher_name=ca_sel_teacher,
                    student_name=ca_sel_student,
                    teacher_user=ca_tch_user
                )

                if not df_filtered.empty:
                    s_c_ca = "student" if "student" in df_filtered.columns else "Student"
                    df_filtered = df_filtered[df_filtered[s_c_ca].apply(clean_str_val) != ""].copy()
                    df_filtered["_peq_chk"] = [_eval_peq_row(r.to_dict()) for _, r in df_filtered.iterrows()]
                    df_filtered = df_filtered[df_filtered["_peq_chk"] > 0].drop(columns=["_peq_chk"]).copy()

                if ca_sel_term == "Cả năm (So sánh từng cột theo Tháng)":
                    st.markdown(f"##### 📅 Bảng Tổng Hợp Điểm EQ Theo Từng Tháng (Cả Năm — {my_code})")
                    ca_pivot_df, ca_ord_months = build_yearly_pivot_df(df_filtered, include_meta=True)
                    st.dataframe(ca_pivot_df, use_container_width=True, hide_index=True)

                    if not df_filtered.empty:
                        df_latest_ca = df_filtered.copy()
                        s_c_ca = "student" if "student" in df_latest_ca.columns else "Student"
                        t_c_ca = "teacher" if "teacher" in df_latest_ca.columns else "Teacher"
                        df_latest_ca["_k"] = df_latest_ca[s_c_ca].apply(clean_key) + "|" + df_latest_ca[t_c_ca].apply(clean_key)
                        df_latest_ca = df_latest_ca.drop_duplicates(subset=["_k"], keep="last").drop(columns=["_k"])
                        render_eq_charts(df_latest_ca, f"({my_code})")
                    else:
                        st.info(f"ℹ️ Không tìm thấy dữ liệu đánh giá EQ phù hợp tại cơ sở {my_code}.")

                    ca_pivot_xlsx = create_styled_yearly_pivot_xlsx(
                        ca_pivot_df, ca_ord_months, ca_sel_class, ca_sel_teacher, my_campus, ca_year_lbl
                    )
                    st.download_button(
                        f"📥 Xuất Báo Cáo EQ Cả Năm Cơ Sở {my_code} Chuẩn Mẫu TFA (.xlsx)",
                        ca_pivot_xlsx,
                        f"Bao_Cao_EQ_Ca_Nam_{my_code}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="ca_pivot_download_btn"
                    )
                else:
                    df_export = format_evaluations_export(df_filtered)
                    st.dataframe(df_export, use_container_width=True, hide_index=True)

                    if not df_filtered.empty:
                        render_eq_charts(df_filtered, f"({my_code} - {ca_sel_term})")
                    else:
                        st.info(f"ℹ️ Không tìm thấy đánh giá EQ 6 tiêu chí phù hợp với bộ lọc tại cơ sở {my_code}.")

                    ca_eval_xlsx = create_styled_evaluations_xlsx(
                        df_export, ca_sel_class, ca_sel_teacher, my_campus,
                        ca_sel_term, ca_year_lbl, include_admin_cols=True
                    )
                    st.download_button(
                        f"📥 Xuất Báo Cáo Đánh Giá EQ Cơ Sở {my_code} Chuẩn Mẫu TFA (.xlsx)",
                        ca_eval_xlsx,
                        f"Bao_Cao_EQ_{my_code}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="ca_eval_download_btn"
                    )

            with tab2:
                st.markdown("##### ⚡ Tự Động Gom Nhật Ký Cảm Xúc Hằng Ngày & Tổng Hợp Báo Cáo (1-Click)")
                st.caption("BGH Cơ sở có thể chủ động xuất báo cáo ngay bất kỳ lúc nào từ dữ liệu Nhật ký ngày của trẻ (lọc đúng theo Khối lớp, Năm học, Tháng, Giáo viên, Học sinh đã chọn ở trên).")

                df_synth = synthesize_daily_logs_report(
                    st.session_state.daily_logs_df,
                    campus_code=my_code,
                    campus_name=my_campus,
                    class_type=ca_sel_class,
                    school_year=ca_sel_year,
                    term_val=ca_sel_term,
                    teacher_name=ca_sel_teacher,
                    student_name=ca_sel_student,
                    teacher_user=ca_tch_user
                )

                if not df_synth.empty:
                    st.dataframe(df_synth, use_container_width=True, hide_index=True)
                    render_eq_charts(df_synth, f"({my_code} - Tự Động Từ Nhật Ký)")
                    ca_synth_xlsx = create_styled_evaluations_xlsx(
                        df_synth, ca_sel_class, ca_sel_teacher, my_campus,
                        f"Tự động từ Nhật ký - {ca_sel_term}", ca_year_lbl, include_admin_cols=True
                    )
                    st.download_button(
                        f"📥 Xuất Báo Cáo EQ Tự Động Từ Nhật Ký {my_code} Chuẩn Mẫu TFA (.xlsx)",
                        ca_synth_xlsx,
                        f"Bao_Cao_EQ_Tu_Dong_{my_code}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="ca_dl_download_btn"
                    )
                else:
                    st.info("ℹ️ Chưa ghi nhận Nhật ký cảm xúc hằng ngày nào phù hợp với bộ lọc đã chọn.")

        elif main_menu == f"📈 3. Bảng So Sánh Xu Hướng ({my_code})":
            st.subheader(f"📈 BẢNG SO SÁNH XU HƯỚNG EQ CƠ SỞ: {my_campus.upper()}")

            c1, c2, c3 = st.columns(3)
            with c1:
                ca_cmp_class = st.selectbox("1. Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="ca_cmp_class")
            with c2:
                ca_cmp_year = st.selectbox("2. Năm học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, key="ca_cmp_year")
            with c3:
                u_df = st.session_state.users_df
                if not u_df.empty and "role" in u_df.columns:
                    tm = (u_df["role"].apply(clean_key) == "teacher") & u_df["campus"].apply(lambda v: is_campus_match(v, my_code, my_campus))
                    if ca_cmp_class != "Tất cả các lớp":
                        tm = tm & u_df["class_name"].apply(lambda v: is_class_match(v, ca_cmp_class))
                    ca_cmp_teachers = u_df[tm]["name"].dropna().unique().tolist()
                else:
                    ca_cmp_teachers = []
                ca_cmp_teacher = st.selectbox("3. Giáo viên:", ["Tất cả giáo viên"] + ca_cmp_teachers, key="ca_cmp_teacher")
                ca_cmp_tuser, _ = get_teacher_keys_by_name(st.session_state.users_df, ca_cmp_teacher)

            df_comp_c = filter_records_multilevel(
                st.session_state.comparisons_df,
                campus_code=my_code,
                campus_name=my_campus,
                class_type=ca_cmp_class,
                school_year=ca_cmp_year,
                teacher_name=ca_cmp_teacher,
                teacher_user=ca_cmp_tuser
            )

            pair_opts_ca = []
            if not df_comp_c.empty:
                p1_c = "period_1" if "period_1" in df_comp_c.columns else "Period_1"
                p2_c = "period_2" if "period_2" in df_comp_c.columns else "Period_2"
                df_comp_c = df_comp_c.copy()
                df_comp_c["_pair_lbl"] = df_comp_c.apply(
                    lambda r: f"{clean_str_val(r.get(p1_c, 'Đợt 1'))} -> {clean_str_val(r.get(p2_c, 'Đợt 2'))}",
                    axis=1
                )
                for lb in df_comp_c["_pair_lbl"].tolist():
                    if lb not in pair_opts_ca:
                        pair_opts_ca.append(lb)

            sel_pair_ca = st.selectbox("🔍 Lọc theo Đợt so sánh:", ["Tất cả đợt so sánh"] + pair_opts_ca, key="ca_cmp_pair")
            if sel_pair_ca != "Tất cả đợt so sánh" and not df_comp_c.empty:
                df_comp_c = df_comp_c[df_comp_c["_pair_lbl"] == sel_pair_ca].copy()

            df_comp_export = format_comparisons_export(df_comp_c)
            st.dataframe(df_comp_export, use_container_width=True, hide_index=True)

            st.markdown(f"##### 📊 Bảng Thống Kê Chỉ Số Biến Thiên Cơ Sở {my_code}")
            st.table(calculate_class_stats(df_comp_c))

            ca_cmp_xlsx = create_styled_comparisons_xlsx(
                df_comp_export, ca_cmp_class, ca_cmp_teacher, my_campus,
                ca_cmp_year, include_admin_cols=True
            )
            st.download_button(
                f"📥 Xuất Bảng Xu Hướng EQ Cơ Sở {my_code} Chuẩn Mẫu TFA (.xlsx)",
                ca_cmp_xlsx,
                f"Bang_Xu_Huong_EQ_{my_code}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="ca_cmp_download_btn"
            )

        else:
            st.subheader(f"📝 NHẬT KÝ CẢM XÚC HẰNG NGÀY CƠ SỞ: {my_campus.upper()}")

            c1, c2 = st.columns(2)
            with c1:
                ca_dl_class = st.selectbox("1. Khối Lớp:", ["Tất cả các lớp"] + TFA_CLASSES, key="ca_dl_class")
            with c2:
                ca_dl_month = st.selectbox("2. Tháng:", ["Tất cả kỳ/tháng"] + [f"Tháng {m}" for m in range(1, 13)], key="ca_dl_month")

            c3, c4 = st.columns(2)
            with c3:
                u_df = st.session_state.users_df
                if not u_df.empty and "role" in u_df.columns:
                    tm = (u_df["role"].apply(clean_key) == "teacher") & u_df["campus"].apply(lambda v: is_campus_match(v, my_code, my_campus))
                    if ca_dl_class != "Tất cả các lớp":
                        tm = tm & u_df["class_name"].apply(lambda v: is_class_match(v, ca_dl_class))
                    ca_dl_teachers = u_df[tm]["name"].dropna().unique().tolist()
                    ca_dl_tusers = [clean_key(u) for u in u_df[tm]["username"].dropna().tolist()]
                else:
                    ca_dl_teachers = []
                    ca_dl_tusers = []
                ca_dl_teacher = st.selectbox("3. Giáo viên:", ["Tất cả giáo viên"] + ca_dl_teachers, key="ca_dl_teacher")
                ca_dl_tuser, ca_dl_tname = get_teacher_keys_by_name(st.session_state.users_df, ca_dl_teacher)
            with c4:
                s_df = st.session_state.students_df
                if not s_df.empty:
                    if ca_dl_teacher != "Tất cả giáo viên":
                        s_dl_f = s_df[s_df["teacher_user"].apply(lambda v: is_teacher_match(v, ca_dl_tuser, ca_dl_tname))]
                    elif ca_dl_tusers:
                        s_dl_f = s_df[s_df["teacher_user"].apply(lambda v: clean_key(v) in ca_dl_tusers)]
                    else:
                        s_dl_f = pd.DataFrame()
                    ca_dl_students = s_dl_f["student_name"].dropna().unique().tolist() if not s_dl_f.empty else []
                else:
                    ca_dl_students = []
                ca_dl_student = st.selectbox("4. Học sinh:", ["Tất cả học sinh"] + ca_dl_students, key="ca_dl_student")

            df_dl_c = filter_records_multilevel(
                st.session_state.daily_logs_df,
                campus_code=my_code,
                campus_name=my_campus,
                class_type=ca_dl_class,
                term_val=ca_dl_month,
                teacher_name=ca_dl_teacher,
                student_name=ca_dl_student,
                teacher_user=ca_dl_tuser
            )

            df_dl_c_export = format_daily_logs_export(df_dl_c)
            st.dataframe(df_dl_c_export, use_container_width=True, hide_index=True)

            ca_dl_xlsx = create_styled_daily_logs_xlsx(
                df_dl_c_export,
                f"CƠ SỞ {my_campus}",
                f"Khối lớp: {ca_dl_class} | Giáo viên: {ca_dl_teacher} | Tháng: {ca_dl_month}"
            )
            st.download_button(
                f"📥 Xuất Nhật Ký Cảm Xúc Cơ Sở {my_code} Chuẩn Mẫu TFA (.xlsx)",
                ca_dl_xlsx,
                f"Nhat_Ky_Cam_Xuc_{my_code}_{datetime.today().strftime('%Y%m%d')}.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="ca_dl_log_download_btn"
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

            my_stds_df = filter_teacher_records(st.session_state.students_df, t_col, user_key, user_info['name'])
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
                        std_note_info = clean_str_val(std_match.iloc[0][n_col]) if n_col in std_match.columns else ""
                        if std_note_info:
                            st.info(f"🏫 Lớp: **{user_info.get('class_name', 'Mầm')}**\n\n📌 **Lưu ý:** {std_note_info}")
                        else:
                            st.info(f"🏫 Lớp: **{user_info.get('class_name', 'Mầm')}**")
                    else:
                        st.info(f"🏫 Lớp: **{user_info.get('class_name', 'Mầm')}**")

                selected_date_str = log_date.strftime("%d/%m/%Y")
                target_date_clean = clean_date_str(selected_date_str)

                d_df = st.session_state.daily_logs_df
                existing_log = None
                if not d_df.empty:
                    d_t_col = "teacher" if "teacher" in d_df.columns else "Teacher"
                    d_s_col = "student" if "student" in d_df.columns else "Student"
                    d_d_col = "date" if "date" in d_df.columns else "Date"
                    match_log_mask = d_df.apply(
                        lambda r: is_teacher_match(r.get(d_t_col), user_key, user_info['name']) and
                                  is_student_match(r.get(d_s_col), std_select) and
                                  clean_date_str(r.get(d_d_col)) == target_date_clean,
                        axis=1
                    )
                    if match_log_mask.any():
                        existing_log = d_df[match_log_mask].iloc[-1]

                is_existing_absent = False
                saved_absent_reason = ""
                if existing_log is not None:
                    ex_emo = clean_str_val(existing_log.get("emotions", existing_log.get("Emotions", "")))
                    ex_note = clean_str_val(existing_log.get("note", existing_log.get("Note", "")))
                    ex_sum = clean_str_val(existing_log.get("summary", existing_log.get("Summary", "")))
                    if "nghỉ học" in ex_emo.lower() or "vắng mặt" in ex_emo.lower() or "[vắng mặt]" in ex_note.lower() or "[vắng mặt]" in ex_sum.lower():
                        is_existing_absent = True
                        saved_absent_reason = ex_note.replace("[VẮNG MẶT]", "").replace("Lý do:", "").strip()
                        if not saved_absent_reason:
                            saved_absent_reason = ex_sum.replace("[VẮNG MẶT]", "").strip()

                if existing_log is not None:
                    if is_existing_absent:
                        st.warning(f"🏖️ **Ngày {selected_date_str}: Bé {std_select} ĐƯỢC GHI NHẬN NGHỈ HỌC / VẮNG MẶT.** Lý do: **{saved_absent_reason or 'Chưa ghi rõ'}**")
                    else:
                        st.success(f"ℹ️ **Đã tìm thấy Nhật ký ngày {selected_date_str} của bé {std_select}.** Bạn có thể xem lại hoặc chỉnh sửa thông tin bên dưới rồi bấm Lưu!")
                else:
                    st.info(f"🗓️ Ngày **{selected_date_str}** chưa có nhật ký. Nếu bé đi học hãy nhập cảm xúc bên dưới; nếu bé nghỉ hãy chọn mục Nghỉ học để ghi rõ lý do!")

                dynamic_prefix = f"{clean_key(std_select)}_{selected_date_str.replace('/', '_')}"
                att_options = ["✅ Có đi học (Ghi nhận cảm xúc)", "🏖️ Nghỉ học / Vắng mặt (Ghi nhận lý do vắng)"]
                att_mode = st.radio(
                    "📋 Trạng thái chuyên cần trong ngày:",
                    att_options,
                    index=1 if is_existing_absent else 0,
                    horizontal=True,
                    key=f"att_mode_{dynamic_prefix}"
                )

                if att_mode.startswith("🏖️"):
                    abs_reasons_base = [
                        "Nghỉ ốm / Khám bệnh",
                        "Nghỉ phép / Gia đình có việc riêng",
                        "Đi du lịch / Về quê",
                        "Nghỉ lễ / Thời tiết xấu",
                        "Lý do khác (Tự nhập bên dưới...)"
                    ]
                    matched_abs_idx = 4
                    custom_abs_init = saved_absent_reason
                    for idx_r, opt_r in enumerate(abs_reasons_base[:-1]):
                        if opt_r.lower() in saved_absent_reason.lower() or (saved_absent_reason and saved_absent_reason.lower() in opt_r.lower()):
                            matched_abs_idx = idx_r
                            break
                    with st.form(key=f"absent_form_{dynamic_prefix}"):
                        st.markdown(f"#### 🏖️ Ghi Nhận Lý Do Nghỉ Học Ngày {selected_date_str} — Bé {std_select}")
                        col_ab1, col_ab2 = st.columns(2)
                        with col_ab1:
                            sel_abs_reason = st.selectbox("📌 Chọn nhanh lý do nghỉ:", abs_reasons_base, index=matched_abs_idx if is_existing_absent else 0)
                        with col_ab2:
                            detail_abs_reason = st.text_input("✍️ Ghi chú chi tiết lý do (VD: Bé sốt nhẹ, phụ huynh đã xin phép cô...):", value=custom_abs_init)
                        btn_save_absent = st.form_submit_button("💾 LƯU TRẠNG THÁI NGHỈ HỌC & LÝ DO")
                        if btn_save_absent:
                            final_abs_reason = detail_abs_reason.strip()
                            if sel_abs_reason != "Lý do khác (Tự nhập bên dưới...)":
                                final_abs_reason = f"{sel_abs_reason} - {final_abs_reason}" if final_abs_reason and sel_abs_reason.lower() not in final_abs_reason.lower() else (final_abs_reason or sel_abs_reason)
                            elif not final_abs_reason:
                                final_abs_reason = "Nghỉ học (Phụ huynh xin phép)"

                            abs_json = json.dumps({"status": "absent", "reason": final_abs_reason}, ensure_ascii=False)
                            d_df = st.session_state.daily_logs_df
                            d_t_col = "teacher" if "teacher" in d_df.columns else "Teacher"
                            d_s_col = "student" if "student" in d_df.columns else "Student"
                            d_d_col = "date" if "date" in d_df.columns else "Date"

                            existing_mask = d_df.apply(
                                lambda r: is_teacher_match(r.get(d_t_col), user_key, user_info['name']) and
                                          is_student_match(r.get(d_s_col), std_select) and
                                          clean_date_str(r.get(d_d_col)) == target_date_clean,
                                axis=1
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
                            st.session_state.daily_logs_df["_d"] = st.session_state.daily_logs_df[d_d_col].apply(clean_date_str)
                            st.session_state.daily_logs_df = st.session_state.daily_logs_df.drop_duplicates(subset=["_t", "_s", "_d"], keep="last").drop(columns=["_t", "_s", "_d"])

                            if save_sheet_to_gas("DailyLogs", st.session_state.daily_logs_df):
                                st.success(f"🏖️ Đã lưu lý do nghỉ học ngày {selected_date_str} cho bé **{std_select}**: {final_abs_reason}")
                                st.rerun()
                else:
                    saved_details_json = {}
                    saved_note_context = ""
                    saved_note_interv = ""
                    saved_summary = ""
                    saved_trend = "Duy trì cảm xúc tích cực, vui vẻ cả ngày"
                    saved_custom_trend = ""

                    if existing_log is not None and not is_existing_absent:
                        saved_note_context = clean_str_val(existing_log.get("note", existing_log.get("Note", "")))
                        saved_note_interv = clean_str_val(existing_log.get("intervention", existing_log.get("Intervention", "")))
                        raw_summary_val = clean_str_val(existing_log.get("summary", existing_log.get("Summary", "")))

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

                        raw_json_str = clean_str_val(existing_log.get("details_json", existing_log.get("Details_Json", "")))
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
                        if not saved_details_json and existing_log is not None and not is_existing_absent:
                            old_emos_text = clean_str_val(existing_log.get("emotions", existing_log.get("Emotions", "")))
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
                            sel_trend = st.selectbox("📈 Xu hướng cảm xúc chung trong ngày:", daily_trend_options, index=trend_index, key=f"trend_sel_{dynamic_prefix}")
                            custom_trend_text = st.text_input("✍️ Nhập xu hướng riêng (khi chọn Khác):", value=saved_custom_trend, key=f"custom_trend_input_{dynamic_prefix}")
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

                            existing_mask = d_df.apply(
                                lambda r: is_teacher_match(r.get(d_t_col), user_key, user_info['name']) and
                                          is_student_match(r.get(d_s_col), std_select) and
                                          clean_date_str(r.get(d_d_col)) == target_date_clean,
                                axis=1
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
                with col_e1: std_eval = st.selectbox("Chọn học sinh:", std_options, index=1 if len(std_options) > 1 else 0)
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

                st.info(f"📘 Bộ tiêu chí: **{curr_age_group}** | 📅 Ngày đánh giá: **{eval_date_str}** | 🏫 Năm học: **{eval_school_year}** | 🗓️ Kỳ: **{term}**")

                if std_eval == "Tất cả học sinh / Cả lớp":
                    st.markdown(f"#### 📋 BẢNG ĐÁNH GIÁ EQ 6 TIÊU CHÍ TOÀN LỚP ({eval_month.upper()} - {eval_school_year})")
                    e_df = st.session_state.evaluations_df
                    e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
                    e_term_col = "term" if "term" in e_df.columns else "Term"
                    e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
                    e_s_col = "student" if "student" in e_df.columns else "Student"
                    df_cls = filter_teacher_records(e_df, e_t_col, user_key, user_info['name'])
                    if not df_cls.empty:
                        if e_y_col in df_cls.columns:
                            df_cls = df_cls[df_cls[e_y_col].apply(lambda v: is_year_match(v, eval_school_year))]
                        if e_term_col in df_cls.columns:
                            df_cls = df_cls[df_cls[e_term_col].apply(lambda v: is_term_match(v, eval_month))]
                    if not df_cls.empty:
                        df_cls = df_cls.copy()
                        df_cls["_s_cln"] = df_cls[e_s_col].apply(clean_key)
                        df_cls = df_cls.drop_duplicates(subset=["_s_cln"], keep="last").drop(columns=["_s_cln"]).reset_index(drop=True)
                        df_cls_export = format_evaluations_export(df_cls)
                        st.dataframe(df_cls_export, use_container_width=True, hide_index=True)
                        xlsx_cls = create_styled_evaluations_xlsx(
                            df_cls_export, user_info.get('class_name', curr_age_group),
                            user_info['name'], user_info['campus'], eval_month, eval_school_year
                        )
                        st.download_button(
                            f"📥 Xuất Bảng Đánh Giá EQ Cả Lớp {eval_month} (.xlsx)",
                            xlsx_cls,
                            f"Danh_Gia_EQ_Lop_{eval_month.replace(' ', '')}_{eval_date_val.strftime('%Y%m%d')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                    else:
                        st.info(f"ℹ️ Chưa có dữ liệu đánh giá nào được lưu cho cả lớp trong {eval_month} ({eval_school_year}).")
                else:
                    sess_pfx = f"{clean_key(std_eval)}_{clean_key(eval_month)}_{clean_key(eval_school_year)}"
                    e_df = st.session_state.evaluations_df
                    saved_eval = None
                    if not e_df.empty:
                        e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
                        e_s_col = "student" if "student" in e_df.columns else "Student"
                        e_term_col = "term" if "term" in e_df.columns else "Term"
                        e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
                        m_saved = e_df[
                            (e_df[e_t_col].apply(lambda v: is_teacher_match(v, user_key, user_info['name']))) &
                            (e_df[e_s_col].apply(lambda v: is_student_match(v, std_eval))) &
                            (e_df[e_term_col].apply(lambda v: is_term_match(v, eval_month))) &
                            (e_df[e_y_col].apply(lambda v: is_year_match(v, eval_school_year)))
                        ]
                        if not m_saved.empty:
                            saved_eval = m_saved.iloc[-1]

                    if saved_eval is not None:
                        st.success(f"ℹ️ **Đã tìm thấy Bảng Đánh Giá EQ {eval_month} đã lưu của bé {std_eval}.** Bạn có thể xem lại hoặc chỉnh sửa rồi bấm Lưu!")

                    mapped_res = auto_map_daily_to_criteria(
                        std_eval, user_info['name'], st.session_state.daily_logs_df,
                        eval_month=eval_month, eval_school_year=eval_school_year, teacher_key=user_key
                    )
                    with st.expander(f"🤖 PHẦN 1: PHÂN TÍCH & GỢI Ý TỰ ĐỘNG TỪ HỆ THỐNG ({eval_month})", expanded=True):
                        if mapped_res:
                            c_sys1, c_sys2 = st.columns([1.2, 1.8])
                            with c_sys1:
                                st.markdown(f"**Điểm gợi ý 6 Tiêu chí:** TC1: `{mapped_res['TC1']}` | TC2: `{mapped_res['TC2']}` | TC3: `{mapped_res['TC3']}` | TC4: `{mapped_res['TC4']}` | TC5: `{mapped_res['TC5']}` | TC6: `{mapped_res['TC6']}`")
                                st.metric("PEQ Hệ Thống Gợi Ý:", f"{mapped_res['P_EQ']:.2f}", delta=mapped_res['Group_Clean'])
                            with c_sys2:
                                st.text_area("📌 Minh chứng trích xuất từ Nhật ký Tháng:", value=mapped_res["Context"], height=100, disabled=True, key=f"sys_ctx_{sess_pfx}")
                            st.info(f"**Kết luận gợi ý:** {mapped_res['Conclusion']}\n\n**Kế hoạch gợi ý:** {mapped_res['Plan']}")
                            if st.button("📋 SAO CHÉP GỢI Ý HỆ THỐNG SANG PHIẾU ĐÁNH GIÁ CỦA CÔ", key=f"btn_copy_sys_{sess_pfx}"):
                                for i in range(1, 7):
                                    st.session_state[f"radio_tc{i}_{sess_pfx}"] = mapped_res[f"TC{i}"]
                                st.session_state[f"inp_ctx_{sess_pfx}"] = mapped_res["Context"]
                                st.session_state[f"inp_cnc_{sess_pfx}"] = mapped_res["Conclusion"]
                                st.session_state[f"inp_pln_{sess_pfx}"] = mapped_res["Plan"]
                                st.rerun()
                        else:
                            st.warning(f"⚠️ Chưa ghi nhận dữ liệu Nhật ký hằng ngày nào cho bé **{std_eval}** trong **{eval_month}** ({eval_school_year}).")

                    st.markdown("---")
                    st.markdown(f"#### 👩‍🏫 PHẦN 2: PHIẾU ĐÁNH GIÁ CHÍNH THỨC CỦA GIÁO VIÊN ({eval_month})")
                    curr_crit_map = CRITERIA_DATA.get(curr_age_group, CRITERIA_DATA["Kindergarten (4-5 tuổi)"])
                    col_c1, col_c2 = st.columns(2)

                    def get_init_tc(tc_idx):
                        if saved_eval is not None:
                            v = int(safe_float(saved_eval.get(f"tc{tc_idx}", 3), 3))
                            return max(1, min(4, v))
                        if mapped_res:
                            return mapped_res[f"TC{tc_idx}"]
                        return 3

                    def_tc1, def_tc2, def_tc3 = get_init_tc(1), get_init_tc(2), get_init_tc(3)
                    def_tc4, def_tc5, def_tc6 = get_init_tc(4), get_init_tc(5), get_init_tc(6)
                    opts = [1, 2, 3, 4]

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
                    c_m1, c_m2 = st.columns(2)
                    with c_m1: st.metric("🏆 ĐIỂM TB CHÍNH THỨC CỦA CÔ (P_EQ):", f"{peq:.2f}")
                    with c_m2: st.metric("🏷️ NHÓM TRẠNG THÁI CHÍNH THỨC:", group_clean)
                    st.markdown("---")

                    def get_init_txt(field, fallback):
                        if saved_eval is not None:
                            val = clean_str_val(saved_eval.get(field, ""))
                            if val:
                                return val
                        return fallback

                    init_ctx = get_init_txt("context", mapped_res["Context"] if mapped_res else f"Ghi nhận thực tế của giáo viên về bé {std_eval} trong {eval_month}...")
                    init_cnc = get_init_txt("conclusion", mapped_res["Conclusion"] if mapped_res else f"Bé {std_eval} đạt PEQ = {peq}, thuộc nhóm {group_clean}.")
                    init_pln = get_init_txt("plan", mapped_res["Plan"] if mapped_res else f"Tiếp tục hỗ trợ và đồng hành cùng bé {std_eval}...")

                    context_input = st.text_area("📝 Bối cảnh / Minh chứng điển hình (Cô ghi nhận chi tiết):", value=init_ctx, key=f"inp_ctx_{sess_pfx}", height=110)
                    conclusion_input = st.text_area("📌 Kết luận xu hướng phát triển (Cô nhận định):", value=init_cnc, key=f"inp_cnc_{sess_pfx}", height=90)
                    plan_input = st.text_area("🎯 Kế hoạch tác động tiếp theo (Cô tự định):", value=init_pln, key=f"inp_pln_{sess_pfx}", height=90)

                    col_save_btn, col_exp_btn = st.columns([1.5, 1.5])
                    with col_save_btn:
                        if st.button("💾 Lưu Bảng Đánh Giá EQ Lên Google Sheets"):
                            e_df = st.session_state.evaluations_df
                            e_t_col = "teacher" if "teacher" in e_df.columns else "Teacher"
                            e_s_col = "student" if "student" in e_df.columns else "Student"
                            e_term_col = "term" if "term" in e_df.columns else "Term"
                            e_y_col = "school_year" if "school_year" in e_df.columns else "School_Year"
                            existing_mask = (
                                (e_df[e_t_col].apply(lambda v: is_teacher_match(v, user_key, user_info['name']))) &
                                (e_df[e_s_col].apply(lambda v: is_student_match(v, std_eval))) &
                                (e_df[e_term_col].apply(lambda v: is_term_match(v, eval_month))) &
                                (e_df[e_y_col].apply(lambda v: is_year_match(v, eval_school_year)))
                            )
                            if existing_mask.any():
                                st.session_state.evaluations_df.loc[existing_mask, "eval_date"] = eval_date_str
                                st.session_state.evaluations_df.loc[existing_mask, "term"] = term
                                st.session_state.evaluations_df.loc[existing_mask, "school_year"] = eval_school_year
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
                                st.success(f"🎉 Đã lưu vĩnh viễn đánh giá EQ {eval_month} cho bé **{std_eval}**!")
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
                            f"📄 Xuất Phiếu Đánh Giá EQ Bé {std_eval} (.xlsx)",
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
                with col_cmp_hdr1: std_comp = st.selectbox("👦/👧 Chọn học sinh cần so sánh:", std_comp_options, index=1 if len(std_comp_options) > 1 else 0)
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

                if std_comp == "Tất cả học sinh / Cả lớp":
                    st.markdown(f"#### 📋 BẢNG SO SÁNH & XU HƯỚNG TOÀN LỚP ({period_1_label} vs {period_2_label})")
                    cls_rows = []
                    for std_n in raw_stds:
                        saved_c = get_comp_record(std_n, user_info['name'], comp_type, period_1_label, period_2_label, comp_school_year, teacher_key=user_key)
                        r1 = get_eval_record_for_period(std_n, user_info['name'], period_1_label, comp_school_year, teacher_key=user_key)
                        r2 = get_eval_record_for_period(std_n, user_info['name'], period_2_label, comp_school_year, teacher_key=user_key)
                        s1_v = saved_c["score_term1"] if (saved_c and saved_c["score_term1"] > 0) else (r1["score"] if r1 else 0.0)
                        s2_v = saved_c["score_term2"] if (saved_c and saved_c["score_term2"] > 0) else (r2["score"] if r2 else 0.0)
                        dv = round(s2_v - s1_v, 2)
                        tr_v = "TIẾN BỘ VƯỢT BẬC" if dv >= 0.5 else ("TIẾN BỘ" if dv > 0 else ("DUY TRÌ ỔN ĐỊNH" if dv == 0 else "CẦN LƯU Ý (THỤT LÙI)"))
                        cnc_v = saved_c["conclusion"] if (saved_c and saved_c["conclusion"]) else (r2["conclusion"] if (r2 and r2["conclusion"]) else f"Bé {std_n} có xu hướng {tr_v.lower()}.")
                        pln_v = saved_c["plan"] if (saved_c and saved_c["plan"]) else (r2["plan"] if (r2 and r2["plan"]) else "Tiếp tục đồng hành hỗ trợ bé.")
                        cls_rows.append({
                            "teacher": user_info['name'], "campus": user_info['campus'],
                            "class": user_info.get('class_name', 'Kindergarten (4-5 tuổi)'), "student": std_n,
                            "school_year": comp_school_year, "comp_type": comp_type,
                            "period_1": period_1_label, "period_2": period_2_label,
                            "score_term1": s1_v, "score_term2": s2_v,
                            "delta": dv, "trend": tr_v,
                            "conclusion": cnc_v, "plan": pln_v, "comp_date": comp_date_str
                        })
                    df_cls_cmp = pd.DataFrame(cls_rows)
                    df_cls_cmp_exp = format_comparisons_export(df_cls_cmp)
                    st.dataframe(df_cls_cmp_exp, use_container_width=True, hide_index=True)
                    st.markdown("##### 📊 Thống kê phân tích tổng hợp toàn lớp")
                    st.table(calculate_class_stats(df_cls_cmp))

                    c_btn1, c_btn2 = st.columns(2)
                    with c_btn1:
                        if st.button("💾 Lưu Bảng So Sánh Cả Lớp Lên Google Sheets"):
                            c_df = st.session_state.comparisons_df
                            c_df = pd.concat([c_df, df_cls_cmp], ignore_index=True)
                            c_t_col = "teacher" if "teacher" in c_df.columns else "Teacher"
                            c_s_col = "student" if "student" in c_df.columns else "Student"
                            c_p1_col = "period_1" if "period_1" in c_df.columns else "Period_1"
                            c_p2_col = "period_2" if "period_2" in c_df.columns else "Period_2"
                            c_df["_t"] = c_df[c_t_col].apply(clean_key)
                            c_df["_s"] = c_df[c_s_col].apply(clean_key)
                            c_df["_p1"] = c_df[c_p1_col].apply(clean_key)
                            c_df["_p2"] = c_df[c_p2_col].apply(clean_key)
                            st.session_state.comparisons_df = c_df.drop_duplicates(subset=["_t", "_s", "_p1", "_p2"], keep="last").drop(columns=["_t", "_s", "_p1", "_p2"])
                            if save_sheet_to_gas("Comparisons", st.session_state.comparisons_df):
                                st.success("🎉 Đã lưu Bảng So Sánh Xu Hướng EQ cho toàn bộ lớp!")
                                st.rerun()
                    with c_btn2:
                        cls_xlsx = create_styled_comparisons_xlsx(
                            df_cls_cmp_exp, user_info.get('class_name', 'Lớp'),
                            user_info['name'], user_info['campus'], comp_school_year, period_1_label, period_2_label
                        )
                        st.download_button(
                            "📥 Xuất Bảng Xu Hướng EQ Cả Lớp (.xlsx)",
                            cls_xlsx,
                            f"Bang_Xu_Huong_EQ_Lop_{comp_date_val.strftime('%Y%m%d')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                else:
                    cmp_key = f"{clean_key(std_comp)}_{clean_key(comp_type)}_{clean_key(period_1_label)}_{clean_key(period_2_label)}_{clean_key(comp_school_year)}"
                    saved_cmp = get_comp_record(std_comp, user_info['name'], comp_type, period_1_label, period_2_label, comp_school_year, teacher_key=user_key)
                    rec1 = get_eval_record_for_period(std_comp, user_info['name'], period_1_label, comp_school_year, teacher_key=user_key)
                    rec2 = get_eval_record_for_period(std_comp, user_info['name'], period_2_label, comp_school_year, teacher_key=user_key)

                    if saved_cmp is not None:
                        st.success(f"ℹ️ **Đã tìm thấy Bảng So Sánh đã lưu cho bé {std_comp} ({period_1_label} vs {period_2_label}).** Nội dung các cô đã đánh giá trước đó được hiển thị đầy đủ bên dưới!")
                    elif rec1 is not None or rec2 is not None:
                        st.info(f"🔗 **Đã tự động liên thông dữ liệu đánh giá của bé {std_comp} từ Mục 3** ({period_1_label} & {period_2_label}) để làm căn cứ so sánh.")

                    init_s1 = saved_cmp["score_term1"] if (saved_cmp and saved_cmp["score_term1"] > 0) else (rec1["score"] if (rec1 and rec1["score"] > 0) else 2.2)
                    init_s2 = saved_cmp["score_term2"] if (saved_cmp and saved_cmp["score_term2"] > 0) else (rec2["score"] if (rec2 and rec2["score"] > 0) else 3.0)
                    init_s1 = max(1.0, min(4.0, float(init_s1)))
                    init_s2 = max(1.0, min(4.0, float(init_s2)))

                    with col_cmp1: score_t1 = st.number_input(f"Điểm {period_1_label}:", min_value=1.0, max_value=4.0, value=init_s1, step=0.1, key=f"cmp_s1_{cmp_key}")
                    with col_cmp2: score_t2 = st.number_input(f"Điểm {period_2_label}:", min_value=1.0, max_value=4.0, value=init_s2, step=0.1, key=f"cmp_s2_{cmp_key}")
                    with col_cmp3:
                        delta_score = round(score_t2 - score_t1, 2)
                        trend_tag = "TIẾN BỘ VƯỢT BẬC" if delta_score >= 0.5 else ("TIẾN BỘ" if delta_score > 0 else ("DUY TRÌ ỔN ĐỊNH" if delta_score == 0 else "CẦN LƯU Ý (THỤT LÙI)"))
                        st.metric("Biến thiên (Delta):", f"{delta_score:+.2f}", delta=trend_tag)

                    app_auto_conc = f"So với {period_1_label} ({score_t1:.2f}đ), sang {period_2_label} ({score_t2:.2f}đ), bé {std_comp} có biến thiên {delta_score:+.2f}đ, xu hướng {trend_tag.lower()}."
                    if rec2 and rec2.get("conclusion"):
                        app_auto_conc += f"\n• Nhận xét {period_2_label} (Mục 3): {rec2['conclusion']}"
                    elif rec1 and rec1.get("conclusion"):
                        app_auto_conc += f"\n• Nhận xét {period_1_label} (Mục 3): {rec1['conclusion']}"

                    if delta_score >= 0.5:
                        app_auto_plan = "Bé tiến bộ vượt bậc. Tiếp tục khuyến khích bé phát huy vai trò tích cực và hỗ trợ bạn bè."
                    elif delta_score > 0:
                        app_auto_plan = "Bé có tiến bộ. Duy trì các hoạt động rèn luyện gọi tên và điều chỉnh cảm xúc đều đặn."
                    elif delta_score == 0:
                        app_auto_plan = "Bé giữ mức ổn định. Tạo thêm tình huống giao tiếp nhóm để nâng cao sự tự tin."
                    else:
                        app_auto_plan = "Bé có dấu hiệu chững/giảm điểm. Cần quan sát sát sao nguyên nhân, đồng hành 1-1 và trao đổi thêm với phụ huynh."
                    if rec2 and rec2.get("plan"):
                        app_auto_plan += f"\n• Kế hoạch {period_2_label} (Mục 3): {rec2['plan']}"

                    with st.expander("🤖 PHẦN 1: TỔNG HỢP & ĐỀ XUẤT TỰ ĐỘNG CỦA HỆ THỐNG (Từ kết quả Đợt 1 & Đợt 2)", expanded=True):
                        c_ref1, c_ref2 = st.columns(2)
                        with c_ref1:
                            st.markdown(f"**📘 Đánh giá {period_1_label} (Mục 3):** " + (f"`{rec1['score']:.2f}đ` — {rec1['conclusion']}" if rec1 else "_Chưa có dữ liệu Mục 3_"))
                        with c_ref2:
                            st.markdown(f"**📗 Đánh giá {period_2_label} (Mục 3):** " + (f"`{rec2['score']:.2f}đ` — {rec2['conclusion']}" if rec2 else "_Chưa có dữ liệu Mục 3_"))
                        st.info(f"**Kết luận đề xuất (App):** {app_auto_conc}\n\n**Kế hoạch đề xuất (App):** {app_auto_plan}")
                        if st.button("📋 Sao chép Gợi ý của App sang phần của Cô", key=f"btn_copy_cmp_{cmp_key}"):
                            st.session_state[f"cmp_c_{cmp_key}"] = app_auto_conc
                            st.session_state[f"cmp_p_{cmp_key}"] = app_auto_plan
                            st.rerun()

                    st.markdown("#### 👩‍🏫 PHẦN 2: KẾT LUẬN & KẾ HOẠCH CHÍNH THỨC CỦA GIÁO VIÊN")
                    init_c = saved_cmp["conclusion"] if (saved_cmp and saved_cmp["conclusion"]) else app_auto_conc
                    init_p = saved_cmp["plan"] if (saved_cmp and saved_cmp["plan"]) else app_auto_plan
                    c_input = st.text_area("📌 Kết luận xu hướng (Cô xác nhận / tự điền):", value=init_c, key=f"cmp_c_{cmp_key}", height=100)
                    p_input = st.text_area("🎯 Kế hoạch tác động tiếp theo (Cô tự điền):", value=init_p, key=f"cmp_p_{cmp_key}", height=100)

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
                                (c_df[c_s_col].apply(lambda v: is_student_match(v, std_comp))) &
                                (c_df[c_type_col].apply(clean_key) == clean_key(comp_type)) &
                                (c_df[c_p1_col].apply(clean_key) == clean_key(period_1_label)) &
                                (c_df[c_p2_col].apply(clean_key) == clean_key(period_2_label))
                            )
                            if existing_mask.any():
                                st.session_state.comparisons_df.loc[existing_mask, "comp_date"] = comp_date_str
                                st.session_state.comparisons_df.loc[existing_mask, "school_year"] = comp_school_year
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
                        single_export_cmp = format_comparisons_export(single_comp_df)
                        single_xlsx_cmp = create_styled_comparisons_xlsx(
                            single_export_cmp, user_info.get('class_name', 'Kindergarten (4-5 tuổi)'),
                            user_info['name'], user_info['campus'], comp_school_year, period_1_label, period_2_label
                        )
                        st.download_button(
                            f"📄 Xuất Bảng So Sánh Bé {std_comp} (.xlsx)",
                            single_xlsx_cmp,
                            f"Bang_So_Sanh_EQ_{std_comp}_{comp_date_val.strftime('%Y%m%d')}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )

        else:
            st.subheader("📊 BÁO CÁO TỔNG HỢP EQ VÀ XU HƯỚNG CỦA LỚP")

            with st.expander("ℹ️ Ghi chú & Hướng dẫn giải thích các trường thông tin (Chuẩn mẫu TFA)", expanded=False):
                st.markdown("""
**1. 6 Tiêu chí đánh giá EQ & Thang đo (Mức 1 = 1 điểm -> Mức 4 = 4 điểm):**
- **TC1:** Nhận biết cảm xúc bản thân | **TC2:** Gọi tên và diễn đạt cảm xúc | **TC3:** Điều chỉnh và kiểm soát cảm xúc
- **TC4:** Đồng cảm và quan hệ xã hội | **TC5:** Ảnh hưởng môi trường đến cảm xúc | **TC6:** Phản ứng khi cảm xúc được công nhận

**2. Công thức tính & Phân loại 3 nhóm trạng thái:**
- **Công thức:** `P_EQ = (TC1 + TC2 + TC3 + TC4 + TC5 + TC6) / 6`
- 🟢 **DUY TRÌ (3.20 – 4.00):** Phong độ ổn định, kiểm soát cảm xúc tốt. *Hướng tác động:* Tiếp tục duy trì, khuyến khích trẻ phát huy vai trò gương mẫu.
- 🟠 **CẦN CẢI THIỆN (2.00 – 3.19):** Đang phát triển, đôi lúc cần gợi mở hỗ trợ. *Hướng tác động:* Tăng cường góc bình tĩnh, phản hồi tích cực.
- 🔴 **HỖ TRỢ ĐẶC BIỆT (< 2.00):** Cần can thiệp sát sao 1-1. *Hướng tác động:* Phối hợp chặt chẽ cùng phụ huynh và chuyên gia tâm lý.

**3. Ý nghĩa các cột ở chế độ Cả năm (Theo Tháng):**
- **Tháng 9 -> Tháng 5:** Điểm `P_EQ` từng tháng của bé (ô **`—`** nghĩa là tháng đó chưa có đánh giá chính thức).
- **Điểm mới nhất:** Điểm `P_EQ` ở tháng gần nhất có dữ liệu. | **Biến thiên:** Chênh lệch giữa tháng mới nhất và tháng đầu tiên có dữ liệu (`+` là tiến bộ, `-` là giảm).
                """)

            col_f1, col_f2 = st.columns(2)
            with col_f1:
                rpt_year = st.selectbox("📅 Chọn Năm học:", ["Tất cả năm học"] + SCHOOL_YEAR_OPTIONS, index=0, key="gv_rpt_year")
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
            df_my_comp_raw = filter_teacher_records(st.session_state.comparisons_df, tc_col, user_key, user_info['name'])
            if not df_my_comp_raw.empty and rpt_year != "Tất cả năm học":
                yc_c = "school_year" if "school_year" in df_my_comp_raw.columns else "School_Year"
                if yc_c in df_my_comp_raw.columns:
                    df_my_comp_raw = df_my_comp_raw[df_my_comp_raw[yc_c].apply(lambda v: is_year_match(v, rpt_year))]

            pair_labels = []
            if not df_my_comp_raw.empty:
                sc_c = "student" if "student" in df_my_comp_raw.columns else "Student"
                p1_c = "period_1" if "period_1" in df_my_comp_raw.columns else "Period_1"
                p2_c = "period_2" if "period_2" in df_my_comp_raw.columns else "Period_2"
                s1_c = "score_term1" if "score_term1" in df_my_comp_raw.columns else "Score_Term1"
                s2_c = "score_term2" if "score_term2" in df_my_comp_raw.columns else "Score_Term2"

                df_my_comp_raw = df_my_comp_raw[df_my_comp_raw[sc_c].apply(clean_str_val) != ""].copy()
                df_my_comp_raw["_s1v"] = df_my_comp_raw[s1_c].apply(lambda x: safe_float(x, 0.0)) if s1_c in df_my_comp_raw.columns else 0.0
                df_my_comp_raw["_s2v"] = df_my_comp_raw[s2_c].apply(lambda x: safe_float(x, 0.0)) if s2_c in df_my_comp_raw.columns else 0.0
                df_my_comp_raw = df_my_comp_raw[(df_my_comp_raw["_s1v"] > 0) | (df_my_comp_raw["_s2v"] > 0)].copy()

                if not df_my_comp_raw.empty:
                    df_my_comp_raw["_pair_lbl"] = df_my_comp_raw.apply(
                        lambda r: f"{clean_str_val(r.get(p1_c, 'Đợt 1'))} -> {clean_str_val(r.get(p2_c, 'Đợt 2'))}",
                        axis=1
                    )
                    for lbl in df_my_comp_raw["_pair_lbl"].tolist():
                        if lbl not in pair_labels:
                            pair_labels.append(lbl)

            comp_filter_options = ["Mỗi học sinh 1 dòng mới nhất (Chuẩn sĩ số lớp)"] + pair_labels
            sel_comp_filter = st.selectbox(
                "🔍 Chọn đợt so sánh cần xem & xuất file:",
                comp_filter_options,
                index=0,
                key="gv_rpt_comp_filter"
            )

            def _build_comp_row_for_student(std_name, comp_pool_df):
                if comp_pool_df is not None and not comp_pool_df.empty:
                    sc_c = "student" if "student" in comp_pool_df.columns else "Student"
                    m_std = comp_pool_df[comp_pool_df[sc_c].apply(lambda v: is_student_match(v, std_name))]
                    if not m_std.empty:
                        return m_std.iloc[-1].to_dict()
                if not df_my_eval.empty:
                    s_c = "student" if "student" in df_my_eval.columns else "Student"
                    tm_c = "term" if "term" in df_my_eval.columns else "Term"
                    d_c = "eval_date" if "eval_date" in df_my_eval.columns else "Eval_Date"
                    m_ev = df_my_eval[df_my_eval[s_c].apply(lambda v: is_student_match(v, std_name))]
                    if not m_ev.empty:
                        school_month_order = [9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8]
                        m_scores = {}
                        for _, er in m_ev.iterrows():
                            mn = extract_month_num(er.get(tm_c, ""), er.get(d_c, ""))
                            pv = _eval_peq_row(er.to_dict())
                            if mn is not None and pv > 0:
                                m_scores[mn] = (pv, clean_str_val(er.get("conclusion", "")), clean_str_val(er.get("plan", "")), clean_date_str(er.get(d_c, "")))
                        avail_ms = [m for m in school_month_order if m in m_scores]
                        if len(avail_ms) >= 2:
                            m1, m2 = avail_ms[0], avail_ms[-1]
                            s1v, _, _, _ = m_scores[m1]
                            s2v, c2v, p2v, d2v = m_scores[m2]
                            dv = round(s2v - s1v, 2)
                            trv = "TIẾN BỘ VƯỢT BẬC" if dv >= 0.5 else ("TIẾN BỘ" if dv > 0 else ("DUY TRÌ ỔN ĐỊNH" if dv == 0 else "CẦN LƯU Ý (THỤT LÙI)"))
                            return {
                                "teacher": user_info['name'], "campus": user_info['campus'],
                                "class": user_info.get('class_name', 'Lớp'), "student": std_name,
                                "school_year": lbl_y, "comp_type": "Tự nối từ Mục 3",
                                "period_1": f"Tháng {m1}", "period_2": f"Tháng {m2}",
                                "score_term1": s1v, "score_term2": s2v, "delta": dv,
                                "trend": f"{trv} (Tự nối Mục 3)",
                                "conclusion": c2v or f"Bé {std_name} có xu hướng {trv.lower()} từ Tháng {m1} đến Tháng {m2}.",
                                "plan": p2v or "Tiếp tục theo dõi & cập nhật Mục 4.",
                                "comp_date": d2v
                            }
                        elif len(avail_ms) == 1:
                            m1 = avail_ms[0]
                            s1v, c1v, p1v, d1v = m_scores[m1]
                            return {
                                "teacher": user_info['name'], "campus": user_info['campus'],
                                "class": user_info.get('class_name', 'Lớp'), "student": std_name,
                                "school_year": lbl_y, "comp_type": "Mới có 1 đợt",
                                "period_1": f"Tháng {m1}", "period_2": "—",
                                "score_term1": s1v, "score_term2": 0.0, "delta": 0.0,
                                "trend": "Chưa đủ 2 đợt để so sánh",
                                "conclusion": c1v or f"Mới có dữ liệu Tháng {m1} ({s1v:.2f}đ).",
                                "plan": p1v or "Chờ đánh giá tháng tiếp theo.",
                                "comp_date": d1v
                            }
                return {
                    "teacher": user_info['name'], "campus": user_info['campus'],
                    "class": user_info.get('class_name', 'Lớp'), "student": std_name,
                    "school_year": lbl_y, "comp_type": "—",
                    "period_1": "—", "period_2": "—",
                    "score_term1": 0.0, "score_term2": 0.0, "delta": 0.0,
                    "trend": "Chưa so sánh",
                    "conclusion": "Chưa có dữ liệu so sánh.",
                    "plan": "Cập nhật đánh giá ở Mục 3 & Mục 4.",
                    "comp_date": ""
                }

            comp_pool = df_my_comp_raw.copy() if not df_my_comp_raw.empty else pd.DataFrame()
            if not comp_pool.empty and sel_comp_filter != "Mỗi học sinh 1 dòng mới nhất (Chuẩn sĩ số lớp)":
                comp_pool = comp_pool[comp_pool["_pair_lbl"] == sel_comp_filter].copy()

            target_roster = roster_list if roster_list else []
            if not target_roster and not df_my_eval.empty:
                s_c = "student" if "student" in df_my_eval.columns else "Student"
                target_roster = df_my_eval[s_c].dropna().unique().tolist()
            if not target_roster and not comp_pool.empty:
                sc_c = "student" if "student" in comp_pool.columns else "Student"
                target_roster = comp_pool[sc_c].dropna().unique().tolist()

            aligned_comp_rows = [_build_comp_row_for_student(sn, comp_pool) for sn in target_roster]
            df_my_comp = pd.DataFrame(aligned_comp_rows) if aligned_comp_rows else pd.DataFrame()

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
