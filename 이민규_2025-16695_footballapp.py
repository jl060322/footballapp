
import os
from datetime import date
from io import StringIO

import requests
from bs4 import BeautifulSoup
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


# =========================================================
# 0. 기본 설정
# =========================================================
st.set_page_config(
    page_title="축구 선수 기록 관리 웹앱",
    page_icon="⚽",
    layout="wide"
)

BASE_DATA_CANDIDATES = [
    "Top5_League_Players_2017to2024_dataset.csv",
    "players_data-2025_2026.csv",
    "source_players.csv",
    "players_dataset.csv"
]

TEAM_SEASON_CODES = {
    "2017-2018": "1718",
    "2018-2019": "1819",
    "2019-2020": "1920",
    "2020-2021": "2021",
    "2021-2022": "2122",
    "2022-2023": "2223",
    "2023-2024": "2324",
    "2024-2025": "2425",
    "2025-2026": "2526",
}

TEAM_LEAGUE_CODES = {
    "프리미어리그": "E0",
    "라리가": "SP1",
    "분데스리가": "D1",
    "세리에A": "I1",
    "리그앙": "F1",
}

PROFILE_FILE = "managed_players.csv"
RECORD_FILE = "match_records.csv"
SAVED_SOURCE_FILE = "source_players.csv"

RESULT_OPTIONS = ["승", "무", "패"]
POSITION_OPTIONS = ["전체", "GK", "DF", "MF", "FW"]


# =========================================================
# 1. 화면 디자인
# =========================================================
st.markdown(
    """
    <style>
    .main-title {
        background: linear-gradient(135deg, #0f5132, #198754);
        color: white;
        padding: 28px 30px;
        border-radius: 22px;
        margin-bottom: 20px;
        box-shadow: 0 4px 16px rgba(0,0,0,0.12);
    }
    .main-title h1 {
        margin: 0;
        font-size: 38px;
        font-weight: 850;
    }
    .main-title p {
        margin-top: 8px;
        font-size: 17px;
        opacity: 0.95;
    }
    .card {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 18px;
        padding: 18px;
        text-align: center;
        min-height: 108px;
    }
    .card-label {
        color: #64748b;
        font-size: 15px;
        margin-bottom: 8px;
    }
    .card-value {
        color: #0f766e;
        font-size: 30px;
        font-weight: 850;
    }
    .info-box {
        background: #ecfeff;
        border-left: 7px solid #0891b2;
        border-radius: 14px;
        padding: 16px 18px;
        line-height: 1.8;
    }
    .warn-box {
        background: #fff7ed;
        border-left: 7px solid #f97316;
        border-radius: 14px;
        padding: 16px 18px;
        line-height: 1.7;
    }
    </style>
    """,
    unsafe_allow_html=True
)


# =========================================================
# 2. 공통 유틸
# =========================================================
def find_base_data_file():
    for filename in BASE_DATA_CANDIDATES:
        if os.path.exists(filename):
            return filename
    return None


def find_base_data_files():
    return [filename for filename in BASE_DATA_CANDIDATES if os.path.exists(filename)]


def format_season(value):
    """시즌 표기를 화면에서 보기 좋게 통일한다.
    예: 1718 -> 2017-2018, 2425 -> 2024-2025, 2025-2026 -> 2025-2026
    """
    text = str(value).strip()
    if text == "" or text.lower() == "nan" or text == "미상":
        return "미상"

    # 1718, 1819, 1920, 2021, 2122 ... 형태 처리
    if text.replace(".", "", 1).isdigit():
        num = int(float(text))
        if 1000 <= num <= 9999:
            first_two = num // 100
            last_two = num % 100
            start_year = 2000 + first_two
            # 1718 -> 2017-2018, 2021 -> 2020-2021
            end_year = 2000 + last_two
            return f"{start_year}-{end_year}"
        if 1900 <= num <= 2100:
            return str(num)

    # 이미 2025-2026 형태면 그대로 유지
    if "-" in text:
        parts = text.split("-")
        if len(parts) >= 2:
            left = parts[0].strip()
            right = parts[1].strip()
            if left.replace(".", "", 1).isdigit() and right.replace(".", "", 1).isdigit():
                left_num = int(float(left))
                right_num = int(float(right))
                if left_num < 100:
                    left_num = 2000 + left_num
                if right_num < 100:
                    right_num = 2000 + right_num
                return f"{left_num}-{right_num}"

    return text


def season_sort_value(value):
    text = str(value).strip()
    if text == "" or text.lower() == "nan" or text == "미상":
        return 0
    if "-" in text:
        first = text.split("-")[0].strip()
        return int(float(first)) if first.replace(".", "", 1).isdigit() else 0
    return int(float(text)) if text.replace(".", "", 1).isdigit() else 0


def safe_to_numeric(series):
    return (
        series.astype(str)
        .str.replace(",", ".", regex=False)
        .str.replace("%", "", regex=False)
        .str.replace("nan", "", regex=False)
        .str.strip()
        .replace("", "0")
        .pipe(pd.to_numeric, errors="coerce")
        .fillna(0)
    )


def normalize_position(pos):
    text = str(pos).upper()
    if "GK" in text:
        return "GK"
    if "DF" in text or "FB" in text or "CB" in text or "LB" in text or "RB" in text:
        return "DF"
    if "MF" in text or "DM" in text or "CM" in text or "AM" in text:
        return "MF"
    if "FW" in text or "ST" in text or "LW" in text or "RW" in text:
        return "FW"
    return text if text not in ["NAN", ""] else "미분류"


def load_raw_source_data(path):
    """
    Kaggle CSV는 데이터셋에 따라 세미콜론(;) 또는 콤마(,) 구분자를 사용한다.
    먼저 ; 기준으로 읽고 컬럼이 1개만 나오면 콤마 기준으로 다시 읽는다.
    """
    try:
        df = pd.read_csv(path, sep=";", low_memory=False)
        if len(df.columns) <= 1:
            df = pd.read_csv(path, low_memory=False)
        return df
    except Exception:
        return pd.read_csv(path, low_memory=False)


def normalize_source_data(raw_df):
    """
    Kaggle 5대 리그 선수 통계 데이터를 웹앱에서 쓰기 쉬운 한글 컬럼으로 정리한다.
    원본 컬럼 예:
    league, season, team, player, pos_, Playing Time_MP, Performance_Gls,
    Performance_Ast, Total_Cmp%, Standard_Sh, Tackles_Tkl 등
    """
    df = raw_df.copy()

    rename_map = {
        "league": "리그",
        "season": "시즌",
        "team": "소속팀",
        "player": "선수명",
        "nation_": "국적",
        "pos_": "포지션",
        "age_": "나이",
        "born_": "출생연도",
        "Playing Time_MP": "경기수",
        "Playing Time_Starts": "선발",
        "Playing Time_Min": "출전시간",
        "Performance_Gls": "득점",
        "Performance_Ast": "도움",
        "Performance_G+A": "공격포인트",
        "Standard_Sh": "슈팅수",
        "Standard_SoT": "유효슈팅",
        "Total_Cmp%": "패스성공률",
        "Cmp%_stats_passing": "패스성공률",
        "Total_Cmp%_stats_passing": "패스성공률",
        "Cmp%": "패스성공률",
        "Tackles_Tkl": "태클수",
        "Int_": "인터셉트",
        "Expected_xG": "기대득점",
        "Expected_xAG": "기대도움",
        "Per 90 Minutes_Gls": "90분당득점",
        "Per 90 Minutes_Ast": "90분당도움",

        # 2025~2026 최신 데이터 컬럼
        "Comp": "리그",
        "Squad": "소속팀",
        "Player": "선수명",
        "Nation": "국적",
        "Pos": "포지션",
        "Age": "나이",
        "Born": "출생연도",
        "MP": "경기수",
        "Starts": "선발",
        "Min": "출전시간",
        "Gls": "득점",
        "Ast": "도움",
        "G+A": "공격포인트",
        "Sh": "슈팅수",
        "SoT": "유효슈팅",
        "Int": "인터셉트",
        "Tkl": "태클수",
        "TklW": "태클수",
    }

    df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})

    if "시즌" not in df.columns:
        df["시즌"] = "2025-2026"

    required_cols = ["리그", "시즌", "소속팀", "선수명", "포지션"]
    for col in required_cols:
        if col not in df.columns:
            df[col] = "미상"

    numeric_cols = [
        "나이", "출생연도", "경기수", "선발", "출전시간", "득점", "도움",
        "공격포인트", "슈팅수", "유효슈팅", "패스성공률", "태클수", "인터셉트",
        "기대득점", "기대도움", "90분당득점", "90분당도움"
    ]

    for col in numeric_cols:
        # 2025-2026 데이터처럼 패스 성공률 컬럼이 없는 파일은 0으로 채우지 않고 결측값으로 둔다.
        # 그래야 실제로 값이 없는 선수가 패스 성공률 0 또는 100처럼 잘못 표시되지 않는다.
        if col not in df.columns:
            if col == "패스성공률":
                df[col] = pd.NA
            else:
                df[col] = 0

        if col == "패스성공률":
            df[col] = pd.to_numeric(
                df[col].astype(str)
                .str.replace(",", ".", regex=False)
                .str.replace("%", "", regex=False)
                .str.strip()
                .replace(["", "nan", "None", "<NA>"], pd.NA),
                errors="coerce"
            )
        else:
            df[col] = safe_to_numeric(df[col])

    df["포지션그룹"] = df["포지션"].apply(normalize_position)

    if "공격포인트" not in df.columns or df["공격포인트"].sum() == 0:
        df["공격포인트"] = df["득점"] + df["도움"]

    pass_score = df["패스성공률"].fillna(0)
    df["경기기여도"] = (
        df["득점"] * 2.5
        + df["도움"] * 2.0
        + pass_score * 0.03
        + df["슈팅수"] * 0.08
        + df["태클수"] * 0.12
        + df["인터셉트"] * 0.12
    ).round(1)

    # 화면 표시용 시즌 형식을 통일하고, 정렬용 숫자값을 별도로 만든다.
    df["시즌"] = df["시즌"].apply(format_season)
    df["시즌정렬값"] = df["시즌"].apply(season_sort_value)

    df["선수키"] = (
        df["선수명"].astype(str)
        + " | " + df["소속팀"].astype(str)
        + " | " + df["시즌"].astype(str)
    )

    display_cols = [
        "선수키", "선수명", "리그", "시즌", "시즌정렬값", "소속팀", "국적", "포지션", "포지션그룹",
        "나이", "경기수", "선발", "출전시간", "득점", "도움", "공격포인트",
        "슈팅수", "유효슈팅", "패스성공률", "태클수", "인터셉트", "기대득점",
        "기대도움", "90분당득점", "90분당도움", "경기기여도"
    ]
    existing_cols = [c for c in display_cols if c in df.columns]

    return df[existing_cols].dropna(subset=["선수명"]).reset_index(drop=True)


@st.cache_data
def load_source_data_cached(path):
    raw = load_raw_source_data(path)
    return normalize_source_data(raw)


@st.cache_data
def load_source_data_multi_cached(paths):
    frames = []
    for path in paths:
        raw = load_raw_source_data(path)
        normalized = normalize_source_data(raw)
        normalized["데이터파일"] = os.path.basename(path)
        frames.append(normalized)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def create_local_files():
    if not os.path.exists(PROFILE_FILE):
        pd.DataFrame(
            columns=[
                "선수명", "소속팀", "리그", "포지션", "사진URL", "설명", "등록방식"
            ]
        ).to_csv(PROFILE_FILE, index=False, encoding="utf-8-sig")

    if not os.path.exists(RECORD_FILE):
        pd.DataFrame(
            columns=[
                "선수명", "경기날짜", "상대팀", "득점", "도움", "패스성공률",
                "슈팅수", "태클수", "출전시간", "경기결과", "포지션변경", "메모"
            ]
        ).to_csv(RECORD_FILE, index=False, encoding="utf-8-sig")


def load_profiles():
    create_local_files()
    return pd.read_csv(PROFILE_FILE)


def save_profiles(df):
    df.to_csv(PROFILE_FILE, index=False, encoding="utf-8-sig")


def load_records():
    create_local_files()
    df = pd.read_csv(RECORD_FILE)
    if not df.empty and "경기날짜" in df.columns:
        df["경기날짜"] = pd.to_datetime(df["경기날짜"], errors="coerce")
    return df


def save_records(df):
    df.to_csv(RECORD_FILE, index=False, encoding="utf-8-sig")


def custom_record_stats(records_df):
    if records_df.empty:
        return pd.DataFrame(
            columns=[
                "선수명", "입력경기수", "입력총득점", "입력총도움", "입력평균패스성공률",
                "입력평균슈팅수", "입력평균태클수", "입력총출전시간", "입력기여도"
            ]
        )

    numeric_cols = ["득점", "도움", "패스성공률", "슈팅수", "태클수", "출전시간"]
    for col in numeric_cols:
        records_df[col] = safe_to_numeric(records_df[col])

    stats = records_df.groupby("선수명").agg(
        입력경기수=("선수명", "count"),
        입력총득점=("득점", "sum"),
        입력총도움=("도움", "sum"),
        입력평균패스성공률=("패스성공률", "mean"),
        입력평균슈팅수=("슈팅수", "mean"),
        입력평균태클수=("태클수", "mean"),
        입력총출전시간=("출전시간", "sum"),
    ).reset_index()

    stats["입력기여도"] = (
        stats["입력총득점"] * 2.5
        + stats["입력총도움"] * 2
        + stats["입력평균패스성공률"] * 0.03
        + stats["입력평균슈팅수"] * 0.2
        + stats["입력평균태클수"] * 0.2
    ).round(1)

    round_cols = ["입력평균패스성공률", "입력평균슈팅수", "입력평균태클수"]
    for col in round_cols:
        stats[col] = stats[col].round(1)

    return stats


def build_combined_stats(source_df, records_df):
    base = source_df.copy()
    if "시즌정렬값" not in base.columns:
        base["시즌"] = base["시즌"].apply(format_season)
        base["시즌정렬값"] = base["시즌"].apply(season_sort_value)
    latest = (
        base.sort_values("시즌정렬값")
        .groupby(["선수명", "소속팀"], as_index=False)
        .tail(1)
    )

    user_stats = custom_record_stats(records_df)
    combined = latest.merge(user_stats, on="선수명", how="left")
    fill_cols = [
        "입력경기수", "입력총득점", "입력총도움", "입력평균패스성공률",
        "입력평균슈팅수", "입력평균태클수", "입력총출전시간", "입력기여도"
    ]
    for col in fill_cols:
        if col in combined.columns:
            combined[col] = combined[col].fillna(0)

    combined["통합득점"] = combined["득점"] + combined.get("입력총득점", 0)
    combined["통합도움"] = combined["도움"] + combined.get("입력총도움", 0)
    combined["통합출전시간"] = combined["출전시간"] + combined.get("입력총출전시간", 0)
    combined["통합기여도"] = combined["경기기여도"] + combined.get("입력기여도", 0)

    return combined


def render_metric_card(label, value):
    st.markdown(
        f"""
        <div class="card">
            <div class="card-label">{label}</div>
            <div class="card-value">{value}</div>
        </div>
        """,
        unsafe_allow_html=True
    )


def player_selector_from_source(source_df, label="선수 선택"):
    seasons = sorted(source_df["시즌"].dropna().astype(str).unique().tolist(), key=season_sort_value, reverse=True)
    selected_season = st.selectbox("시즌 선택", seasons)
    season_df = source_df[source_df["시즌"] == selected_season].copy()

    search = st.text_input("선수명 빠른 검색")
    if search:
        season_df = season_df[season_df["선수명"].str.contains(search, case=False, na=False)]

    if season_df.empty:
        st.warning("검색 결과가 없습니다.")
        return None, pd.DataFrame()

    selected_key = st.selectbox(label, season_df["선수키"].sort_values().unique())
    selected_row = season_df[season_df["선수키"] == selected_key].iloc[0]
    return selected_row, season_df




def searchable_selectbox(label, options, search_label="선수명 검색", key_prefix="player"):
    clean_options = sorted([str(x) for x in options if pd.notna(x)])
    keyword = st.text_input(search_label, key=f"{key_prefix}_search")
    filtered_options = clean_options
    if keyword:
        filtered_options = [x for x in clean_options if keyword.lower() in x.lower()]
    if not filtered_options:
        st.warning("검색 결과가 없습니다. 검색어를 줄이거나 다시 입력하세요.")
        return None
    st.caption(f"선택 가능 선수: {len(filtered_options):,}명")
    return st.selectbox(label, filtered_options, key=f"{key_prefix}_select")


def searchable_multiselect(label, options, default=None, search_label="선수명 검색", key_prefix="players"):
    clean_options = sorted([str(x) for x in options if pd.notna(x)])
    keyword = st.text_input(search_label, key=f"{key_prefix}_search")
    filtered_options = clean_options
    if keyword:
        filtered_options = [x for x in clean_options if keyword.lower() in x.lower()]
    if not filtered_options:
        st.warning("검색 결과가 없습니다. 검색어를 줄이거나 다시 입력하세요.")
        return []
    default = default or []
    default = [x for x in default if x in filtered_options]
    st.caption(f"선택 가능 선수: {len(filtered_options):,}명")
    return st.multiselect(label, filtered_options, default=default, key=f"{key_prefix}_multi")


# =========================================================
# 2-1. BeautifulSoup 기반 팀 리그 데이터 수집 유틸
# =========================================================
@st.cache_data(ttl=3600)
def scrape_football_data_csv_links():
    """football-data.co.uk 페이지에서 CSV 링크를 BeautifulSoup로 수집한다."""
    page_url = "https://www.football-data.co.uk/data.php"
    headers = {"User-Agent": "Mozilla/5.0"}
    response = requests.get(page_url, headers=headers, timeout=15)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(strip=True)
        if href.lower().endswith(".csv") or "/mmz4281/" in href:
            full_url = href if href.startswith("http") else "https://www.football-data.co.uk/" + href.lstrip("/")
            links.append({"링크텍스트": text, "CSV_URL": full_url})
    return pd.DataFrame(links).drop_duplicates()


@st.cache_data(ttl=3600)
def load_team_match_data(season_code, league_code):
    url = f"https://www.football-data.co.uk/mmz4281/{season_code}/{league_code}.csv"
    headers = {"User-Agent": "Mozilla/5.0"}
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    df = pd.read_csv(StringIO(response.text))
    required = ["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "FTR"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"필수 컬럼이 없습니다: {missing}")
    df = df[required].dropna(subset=["HomeTeam", "AwayTeam", "FTHG", "FTAG", "FTR"]).copy()
    df["FTHG"] = pd.to_numeric(df["FTHG"], errors="coerce")
    df["FTAG"] = pd.to_numeric(df["FTAG"], errors="coerce")
    df = df.dropna(subset=["FTHG", "FTAG"])
    df["총득점"] = df["FTHG"] + df["FTAG"]
    df["경기결과"] = df["FTR"].map({"H": "홈승", "D": "무승부", "A": "원정승"})
    return df, url


def make_team_standings(match_df):
    teams = sorted(set(match_df["HomeTeam"]).union(set(match_df["AwayTeam"])))
    rows = []
    for team in teams:
        home = match_df[match_df["HomeTeam"] == team]
        away = match_df[match_df["AwayTeam"] == team]
        played = len(home) + len(away)
        wins = len(home[home["FTR"] == "H"]) + len(away[away["FTR"] == "A"])
        draws = len(home[home["FTR"] == "D"]) + len(away[away["FTR"] == "D"])
        losses = played - wins - draws
        gf = home["FTHG"].sum() + away["FTAG"].sum()
        ga = home["FTAG"].sum() + away["FTHG"].sum()
        gd = gf - ga
        points = wins * 3 + draws
        rows.append({"팀": team, "경기수": played, "승": wins, "무": draws, "패": losses, "득점": int(gf), "실점": int(ga), "득실차": int(gd), "승점": int(points)})
    table = pd.DataFrame(rows).sort_values(["승점", "득실차", "득점"], ascending=False).reset_index(drop=True)
    table.insert(0, "순위", table.index + 1)
    return table


def make_team_game_log(match_df, team):
    games = match_df[(match_df["HomeTeam"] == team) | (match_df["AwayTeam"] == team)].copy()
    rows = []
    for _, row in games.iterrows():
        is_home = row["HomeTeam"] == team
        opponent = row["AwayTeam"] if is_home else row["HomeTeam"]
        gf = row["FTHG"] if is_home else row["FTAG"]
        ga = row["FTAG"] if is_home else row["FTHG"]
        result = "승" if gf > ga else "무" if gf == ga else "패"
        rows.append({"날짜": row["Date"], "상대팀": opponent, "홈/원정": "홈" if is_home else "원정", "득점": int(gf), "실점": int(ga), "결과": result})
    return pd.DataFrame(rows)

# =========================================================
# 3. 데이터 로드
# =========================================================
st.sidebar.title("⚽ 축구 기록 관리")

uploaded_file = st.sidebar.file_uploader(
    "📥 선수 통계 CSV 업로드",
    type=["csv"],
    help="Kaggle에서 받은 Top5 League Players CSV 파일을 업로드하면 앱에서 저장 후 사용합니다."
)

if uploaded_file is not None:
    with open(SAVED_SOURCE_FILE, "wb") as f:
        f.write(uploaded_file.getbuffer())
    st.cache_data.clear()
    st.sidebar.success("CSV를 저장했습니다. 화면을 다시 불러옵니다.")

base_files = find_base_data_files()
base_path = ", ".join(base_files) if base_files else None

if not base_files:
    st.markdown(
        """
        <div class="main-title">
            <h1>⚽ 축구 선수 기록 관리 웹앱</h1>
            <p>먼저 Kaggle에서 받은 선수 통계 CSV 파일을 업로드하거나 app.py와 같은 폴더에 넣어주세요.</p>
        </div>
        """,
        unsafe_allow_html=True
    )
    st.warning("선수 데이터 CSV를 찾지 못했습니다.")
    st.info("파일명을 `Top5_League_Players_2017to2024_dataset.csv`로 두고 app.py와 같은 폴더에 넣으면 자동 인식됩니다.")
    st.stop()

try:
    source_df = load_source_data_multi_cached(tuple(base_files))
except Exception as e:
    st.error("선수 통계 CSV를 읽는 중 오류가 발생했습니다.")
    st.write("오류 내용:", e)
    st.stop()

profiles_df = load_profiles()
records_df = load_records()
combined_df = build_combined_stats(source_df, records_df)

if st.sidebar.button("🔄 데이터 새로고침"):
    st.cache_data.clear()
    st.rerun()

menu = st.sidebar.radio(
    "메뉴 선택",
    [
        "🏠 메인 대시보드",
        "👤 선수 등록/관리",
        "📝 경기 기록 입력",
        "🔍 선수 상세 분석",
        "🆚 선수 비교",
        "🔎 검색 및 필터",
        "🏟️ 팀 리그 기록 비교",
        "📥 데이터 가져오기 도우미",
        "📊 원본 데이터 확인"
    ]
)

st.markdown(
    """
    <div class="main-title">
        <h1>⚽ 축구 선수 기록 관리 웹앱</h1>
        <p>5대 리그 선수 통계 데이터와 사용자가 입력한 경기 기록을 결합하여 선수 관리, 분석, 비교를 수행합니다.</p>
    </div>
    """,
    unsafe_allow_html=True
)

st.caption(f"현재 사용 중인 데이터 파일: {base_path}")


# =========================================================
# 4. 메인 대시보드
# =========================================================
if menu == "🏠 메인 대시보드":
    st.subheader("🏟️ 전체 현황 요약")

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_metric_card("전체 선수 데이터", f"{len(source_df):,}")
    with c2:
        render_metric_card("시즌 수", source_df["시즌"].nunique())
    with c3:
        render_metric_card("팀 수", source_df["소속팀"].nunique())
    with c4:
        render_metric_card("등록 선수", len(profiles_df))
    with c5:
        render_metric_card("입력 경기 기록", len(records_df))

    st.write("")

    recent_records = records_df.sort_values("경기날짜", ascending=False).head(10) if not records_df.empty else records_df

    left, right = st.columns([1.1, 1])

    with left:
        st.subheader("👥 최근 시즌 선수 목록")
        latest_season = sorted(source_df["시즌"].astype(str).unique(), key=season_sort_value)[-1]
        latest_players = source_df[source_df["시즌"] == latest_season]
        show_cols = ["선수명", "소속팀", "리그", "포지션", "경기수", "출전시간", "득점", "도움", "패스성공률", "태클수"]
        st.dataframe(latest_players[[c for c in show_cols if c in latest_players.columns]].head(20), use_container_width=True, hide_index=True)

    with right:
        st.subheader("🗓️ 최근 입력 경기 기록")
        if recent_records.empty:
            st.info("아직 직접 입력한 경기 기록이 없습니다.")
        else:
            st.dataframe(recent_records, use_container_width=True, hide_index=True)

    st.subheader("🥇 최신 시즌 득점 TOP 20")
    top_goals = latest_players.sort_values("득점", ascending=False).head(20)
    fig = px.bar(top_goals, x="선수명", y="득점", color="소속팀", text="득점", title=f"{latest_season} 시즌 득점 상위 선수")
    st.plotly_chart(fig, use_container_width=True)

    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("🎯 도움 TOP 20")
        top_ast = latest_players.sort_values("도움", ascending=False).head(20)
        fig = px.bar(top_ast, x="선수명", y="도움", color="리그", text="도움")
        st.plotly_chart(fig, use_container_width=True)

    with col_b:
        st.subheader("🛡️ 포지션별 평균 기여도")
        pos_df = latest_players.groupby("포지션그룹")["경기기여도"].mean().reset_index()
        fig = px.pie(pos_df, names="포지션그룹", values="경기기여도")
        st.plotly_chart(fig, use_container_width=True)


# =========================================================
# 5. 선수 등록 및 관리
# =========================================================
elif menu == "👤 선수 등록/관리":
    st.subheader("👤 선수 등록 및 관리")

    st.markdown(
        """
        <div class="info-box">
        이 화면은 기획서의 선수 등록 및 관리 기능을 반영합니다. 기존 데이터셋에서 선수를 선택해 등록할 수 있고,
        직접 선수명을 입력해 새로운 프로필도 만들 수 있습니다. 선수 사진 URL과 설명을 추가하여 식별성을 높일 수 있습니다.
        </div>
        """,
        unsafe_allow_html=True
    )

    tab1, tab2, tab3 = st.tabs(["⭐ 데이터에서 선수 등록", "➕ 직접 선수 등록", "🛠️ 수정/삭제"])

    with tab1:
        selected_row, _ = player_selector_from_source(source_df, "등록할 선수 선택")
        if selected_row is not None:
            st.write("선택 선수 정보")
            info_cols = ["선수명", "소속팀", "리그", "시즌", "포지션", "경기수", "출전시간", "득점", "도움"]
            st.dataframe(pd.DataFrame([selected_row[info_cols]]), use_container_width=True, hide_index=True)

            photo_url = st.text_input("선수 사진 URL 입력", key="source_photo")
            desc = st.text_area("선수 설명 / 메모", key="source_desc")

            if st.button("⭐ 관리 선수로 등록"):
                exists = (
                    (profiles_df["선수명"] == selected_row["선수명"])
                    & (profiles_df["소속팀"] == selected_row["소속팀"])
                ).any()

                if exists:
                    st.warning("이미 등록된 선수입니다.")
                else:
                    new_profile = pd.DataFrame([{
                        "선수명": selected_row["선수명"],
                        "소속팀": selected_row["소속팀"],
                        "리그": selected_row["리그"],
                        "포지션": selected_row["포지션그룹"],
                        "사진URL": photo_url,
                        "설명": desc,
                        "등록방식": "데이터셋 선택"
                    }])
                    save_profiles(pd.concat([profiles_df, new_profile], ignore_index=True))
                    st.success("선수를 등록했습니다.")
                    st.rerun()

    with tab2:
        with st.form("manual_player_form"):
            name = st.text_input("선수명")
            team = st.text_input("소속팀")
            league = st.text_input("리그")
            position = st.selectbox("포지션", ["GK", "DF", "MF", "FW", "기타"])
            photo_url = st.text_input("선수 사진 URL")
            desc = st.text_area("선수 설명")
            submitted = st.form_submit_button("➕ 직접 등록")

            if submitted:
                if not name.strip() or not team.strip():
                    st.warning("선수명과 소속팀은 반드시 입력해야 합니다.")
                else:
                    new_profile = pd.DataFrame([{
                        "선수명": name.strip(),
                        "소속팀": team.strip(),
                        "리그": league.strip(),
                        "포지션": position,
                        "사진URL": photo_url.strip(),
                        "설명": desc.strip(),
                        "등록방식": "직접 등록"
                    }])
                    save_profiles(pd.concat([profiles_df, new_profile], ignore_index=True))
                    st.success("선수를 직접 등록했습니다.")
                    st.rerun()

    with tab3:
        st.subheader("📋 등록된 선수 목록")
        st.dataframe(profiles_df, use_container_width=True, hide_index=True)

        if profiles_df.empty:
            st.info("등록된 선수가 없습니다.")
        else:
            edit_label = profiles_df["선수명"] + " | " + profiles_df["소속팀"]
            target = st.selectbox("수정/삭제할 선수 선택", edit_label)
            idx = edit_label[edit_label == target].index[0]
            target_row = profiles_df.loc[idx]

            with st.form("edit_player_form"):
                new_name = st.text_input("선수명", value=str(target_row["선수명"]))
                new_team = st.text_input("소속팀", value=str(target_row["소속팀"]))
                new_league = st.text_input("리그", value=str(target_row["리그"]))
                new_pos = st.selectbox("포지션", ["GK", "DF", "MF", "FW", "기타"], index=0 if str(target_row["포지션"]) not in ["DF", "MF", "FW", "기타"] else ["GK", "DF", "MF", "FW", "기타"].index(str(target_row["포지션"])))
                new_photo = st.text_input("사진URL", value="" if pd.isna(target_row["사진URL"]) else str(target_row["사진URL"]))
                new_desc = st.text_area("설명", value="" if pd.isna(target_row["설명"]) else str(target_row["설명"]))
                update_btn = st.form_submit_button("💾 수정 저장")

                if update_btn:
                    profiles_df.loc[idx, ["선수명", "소속팀", "리그", "포지션", "사진URL", "설명"]] = [
                        new_name, new_team, new_league, new_pos, new_photo, new_desc
                    ]
                    save_profiles(profiles_df)
                    st.success("수정했습니다.")
                    st.rerun()

            if st.button("🗑️ 선택 선수 삭제"):
                new_profiles = profiles_df.drop(index=idx).reset_index(drop=True)
                save_profiles(new_profiles)
                st.success("삭제했습니다.")
                st.rerun()


# =========================================================
# 6. 경기 기록 입력
# =========================================================
elif menu == "📝 경기 기록 입력":
    st.subheader("📝 경기 기록 입력")

    st.markdown(
        """
        <div class="info-box">
        경기 날짜, 상대 팀, 득점, 도움, 패스 성공률, 슈팅 수, 태클 수, 출전 시간, 경기 결과, 포지션 변경 여부를 입력합니다.
        저장된 데이터는 선수 상세 분석과 비교 기능에 즉시 반영됩니다.
        </div>
        """,
        unsafe_allow_html=True
    )

    selectable_names = sorted(set(profiles_df["선수명"].tolist()) | set(source_df["선수명"].tolist()))
    player = searchable_selectbox(
        "선수 선택",
        selectable_names,
        search_label="경기 기록을 입력할 선수 검색",
        key_prefix="record_player"
    )
    if player is None:
        st.stop()

    with st.form("record_input_form"):
        match_date = st.date_input("경기 날짜", value=date.today())
        opponent = st.text_input("상대 팀")
        c1, c2, c3 = st.columns(3)
        with c1:
            goals = st.number_input("득점", min_value=0, step=1)
            shots = st.number_input("슈팅 수", min_value=0, step=1)
        with c2:
            assists = st.number_input("도움", min_value=0, step=1)
            tackles = st.number_input("태클 수", min_value=0, step=1)
        with c3:
            pass_rate = st.slider("패스 성공률", min_value=0, max_value=100, value=80)
            minutes = st.number_input("출전 시간", min_value=0, max_value=130, value=90, step=1)

        result = st.selectbox("경기 결과", RESULT_OPTIONS)
        position_changed = st.selectbox("포지션 변경 여부", ["아니오", "예"])
        memo = st.text_area("경기 메모")
        submitted = st.form_submit_button("💾 경기 기록 저장")

        if submitted:
            if not opponent.strip():
                st.warning("상대 팀을 입력해야 합니다.")
            else:
                new_record = pd.DataFrame([{
                    "선수명": player,
                    "경기날짜": str(match_date),
                    "상대팀": opponent.strip(),
                    "득점": goals,
                    "도움": assists,
                    "패스성공률": pass_rate,
                    "슈팅수": shots,
                    "태클수": tackles,
                    "출전시간": minutes,
                    "경기결과": result,
                    "포지션변경": position_changed,
                    "메모": memo
                }])
                records_save = pd.concat([records_df, new_record], ignore_index=True)
                save_records(records_save)
                st.success("경기 기록을 저장했습니다.")
                st.rerun()

    st.subheader("📋 저장된 경기 기록")

    if records_df.empty:
        st.info("아직 저장된 경기 기록이 없습니다.")
    else:
        records_view = records_df.copy()
        records_view["표시명"] = (
            records_view["경기날짜"].astype(str)
            + " | "
            + records_view["선수명"].astype(str)
            + " vs "
            + records_view["상대팀"].astype(str)
            + " | "
            + records_view["경기결과"].astype(str)
        )

        st.dataframe(
            records_view.drop(columns=["표시명"]),
            use_container_width=True,
            hide_index=True
        )

        st.markdown("### 🗑️ 경기 기록 삭제")

        delete_target = st.selectbox(
            "삭제할 경기 기록 선택",
            records_view["표시명"].tolist()
        )

        if st.button("선택한 경기 기록 삭제"):
            delete_index = records_view[records_view["표시명"] == delete_target].index[0]

            new_records = records_df.drop(index=delete_index).reset_index(drop=True)
            save_records(new_records)

            st.success("선택한 경기 기록을 삭제했습니다.")
            st.rerun()

# =========================================================
# 7. 선수 상세 분석
# =========================================================
elif menu == "🔍 선수 상세 분석":
    st.subheader("🔍 선수 상세 분석")

    player_name = searchable_selectbox(
        "상세 분석할 선수 선택",
        sorted(source_df["선수명"].unique()),
        search_label="상세 분석할 선수 검색",
        key_prefix="detail_player"
    )
    if player_name is None:
        st.stop()
    player_source = source_df[source_df["선수명"] == player_name].sort_values("시즌정렬값")
    player_records = records_df[records_df["선수명"] == player_name].sort_values("경기날짜")

    if player_source.empty:
        st.warning("선수 데이터가 없습니다.")
    else:
        # 선수 상세 화면은 특정 시즌을 선택해서 보고, 그래프는 전체 시즌을 표시한다.
        player_source = player_source.sort_values("시즌정렬값")
        season_options = player_source.sort_values("시즌정렬값", ascending=False)["시즌"].astype(str).unique().tolist()
        selected_detail_season = st.selectbox("상세 지표를 볼 시즌 선택", season_options, key="detail_season_select")
        selected_season_df = player_source[player_source["시즌"].astype(str) == selected_detail_season]
        selected_row = selected_season_df.iloc[-1] if not selected_season_df.empty else player_source.iloc[-1]

        col_info, col_img = st.columns([3, 1])
        with col_info:
            st.markdown(
                f"""
                <div class="info-box">
                    <b>선수명:</b> {selected_row['선수명']}<br>
                    <b>소속팀:</b> {selected_row['소속팀']}<br>
                    <b>리그:</b> {selected_row['리그']}<br>
                    <b>포지션:</b> {selected_row['포지션']} / {selected_row['포지션그룹']}<br>
                    <b>선택 시즌:</b> {selected_row['시즌']}
                </div>
                """,
                unsafe_allow_html=True
            )

        profile_match = profiles_df[profiles_df["선수명"] == player_name]
        with col_img:
            if not profile_match.empty and str(profile_match.iloc[0].get("사진URL", "")).startswith("http"):
                st.image(profile_match.iloc[0]["사진URL"], caption=player_name)
            elif not profile_match.empty:
                st.info(profile_match.iloc[0].get("설명", "등록된 설명 없음"))
            else:
                st.info("사진/설명을 등록하면 여기에 표시됩니다.")

        st.subheader("📋 시즌별 데이터 전체 보기")
        season_show_cols = [
            "시즌", "소속팀", "리그", "포지션", "경기수", "출전시간",
            "득점", "도움", "슈팅수", "패스성공률", "태클수", "인터셉트", "경기기여도"
        ]
        st.dataframe(
            player_source[[c for c in season_show_cols if c in player_source.columns]],
            use_container_width=True,
            hide_index=True
        )

        c1, c2, c3, c4, c5 = st.columns(5)
        with c1:
            st.metric("선택 시즌 득점", int(selected_row.get("득점", 0)))
        with c2:
            st.metric("선택 시즌 도움", int(selected_row.get("도움", 0)))
        with c3:
            st.metric("선택 시즌 출전시간", int(selected_row.get("출전시간", 0)))
        with c4:
            pass_value = selected_row.get("패스성공률", pd.NA)
            st.metric("패스 성공률", "데이터 없음" if pd.isna(pass_value) else f"{float(pass_value):.1f}%")
        with c5:
            st.metric("직접 입력 경기", len(player_records))

        st.subheader("📈 전체 시즌 성과 변화")
        available_metrics = [m for m in ["득점", "도움", "출전시간", "경기기여도"] if m in player_source.columns]
        fig = px.line(
            player_source.sort_values("시즌정렬값"),
            x="시즌",
            y=available_metrics,
            markers=True,
            title=f"{player_name} 전체 시즌 주요 지표"
        )
        st.plotly_chart(fig, use_container_width=True)

        st.subheader(f"🕸️ {selected_detail_season} 시즌 주요 지표 레이더 차트")

        # 2025-2026 선수 CSV에는 패스 성공률 컬럼이 없으므로 해당 시즌은 패스 항목을 제외한다.
        if str(selected_detail_season) == "2025-2026":
            radar_cols = ["득점", "도움", "슈팅수", "태클수", "인터셉트"]
            radar_labels = ["득점", "도움", "슈팅", "태클", "인터셉트"]
        else:
            radar_cols = ["득점", "도움", "슈팅수", "패스성공률", "태클수", "인터셉트"]
            radar_labels = ["득점", "도움", "슈팅", "패스", "태클", "인터셉트"]

        radar_values = []
        for col in radar_cols:
            value = selected_row.get(col, 0)
            radar_values.append(0 if pd.isna(value) else float(value))

        fig2 = go.Figure()
        fig2.add_trace(go.Scatterpolar(
            r=radar_values,
            theta=radar_labels,
            fill="toself",
            name=f"{player_name} {selected_detail_season}"
        ))
        fig2.update_layout(
            polar=dict(radialaxis=dict(visible=True)),
            showlegend=True,
            margin=dict(l=80, r=80, t=60, b=60)
        )
        st.plotly_chart(fig2, use_container_width=True)

        st.subheader("🗓️ 직접 입력 경기 기록")
        if player_records.empty:
            st.info("직접 입력한 경기 기록이 없습니다.")
        else:
            st.dataframe(player_records, use_container_width=True, hide_index=True)
            fig3 = px.line(player_records, x="경기날짜", y=["득점", "도움", "출전시간"], markers=True, title="직접 입력 기록 기준 변화")
            st.plotly_chart(fig3, use_container_width=True)


# =========================================================
# 8. 선수 비교
# =========================================================
elif menu == "🆚 선수 비교":
    st.subheader("🆚 선수 비교")

    latest_season = st.selectbox(
        "비교 기준 시즌",
        sorted(source_df["시즌"].astype(str).unique(), key=season_sort_value, reverse=True)
    )

    season_df = source_df[source_df["시즌"].astype(str) == str(latest_season)].copy()

    # 동명이인 구분을 위해 선수명 + 소속팀으로 표시
    season_df["비교선택키"] = (
        season_df["선수명"].astype(str)
        + " | "
        + season_df["소속팀"].astype(str)
    )

    default_players = (
        season_df.sort_values("득점", ascending=False)["비교선택키"]
        .head(2)
        .tolist()
    )

    selected_keys = st.multiselect(
        "비교할 선수 2명 이상 선택",
        sorted(season_df["비교선택키"].unique()),
        default=default_players,
        help="선수명을 입력하면 목록 안에서 바로 검색할 수 있습니다."
    )

    compare_df = season_df[season_df["비교선택키"].isin(selected_keys)].copy()

    if len(compare_df) < 2:
        st.warning("2명 이상의 선수를 선택하세요.")
    else:
        st.subheader("📋 비교 표")
        show_cols = ["선수명", "소속팀", "리그", "포지션", "경기수", "출전시간", "득점", "도움", "슈팅수", "패스성공률", "태클수", "인터셉트", "경기기여도"]
        st.dataframe(compare_df[[c for c in show_cols if c in compare_df.columns]], use_container_width=True, hide_index=True)

        st.subheader("📊 주요 지표 막대 비교")
        fig = px.bar(
            compare_df,
            x="선수명",
            y=["득점", "도움", "슈팅수", "태클수", "경기기여도"],
            barmode="group",
            title="선수별 주요 지표 비교"
        )
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("🕸️ 레이더 차트 비교")

        # 2025-2026 선수 CSV에는 패스 성공률 컬럼이 없으므로 해당 시즌 비교에서는 패스 항목을 제외한다.
        if str(latest_season) == "2025-2026":
            radar_cols = ["득점", "도움", "슈팅수", "태클수", "인터셉트"]
            radar_labels = ["득점", "도움", "슈팅", "태클", "인터셉트"]
        else:
            radar_cols = ["득점", "도움", "슈팅수", "패스성공률", "태클수", "인터셉트"]
            radar_labels = ["득점", "도움", "슈팅", "패스", "태클", "인터셉트"]

        fig2 = go.Figure()
        for _, row in compare_df.iterrows():
            radar_values = []
            for c in radar_cols:
                value = row.get(c, 0)
                radar_values.append(0 if pd.isna(value) else float(value))
            fig2.add_trace(go.Scatterpolar(
                r=radar_values,
                theta=radar_labels,
                fill="toself",
                name=f"{row['선수명']}({row['소속팀']})"
            ))
        fig2.update_layout(
            polar=dict(radialaxis=dict(visible=True)),
            showlegend=True,
            margin=dict(l=80, r=80, t=60, b=60)
        )
        st.plotly_chart(fig2, use_container_width=True)

        st.subheader("🧭 강점 요약")
        for _, row in compare_df.iterrows():
            best = []
            if row["득점"] >= compare_df["득점"].max():
                best.append("득점")
            if row["도움"] >= compare_df["도움"].max():
                best.append("도움")
            if "패스성공률" in compare_df.columns and str(latest_season) != "2025-2026":
                pass_series = compare_df["패스성공률"].dropna()
                if not pass_series.empty and pd.notna(row.get("패스성공률", pd.NA)) and row["패스성공률"] >= pass_series.max():
                    best.append("패스")
            if row["태클수"] >= compare_df["태클수"].max():
                best.append("수비")
            st.write(f"⚽ **{row['선수명']}**: 강점 지표 → {', '.join(best) if best else '상대적으로 균형형'}")


# =========================================================
# 9. 검색 및 필터
# =========================================================
elif menu == "🔎 검색 및 필터":
    st.subheader("🔎 검색 및 필터")

    filtered = source_df.copy()
    c1, c2, c3, c4 = st.columns(4)

    with c1:
        keyword = st.text_input("선수 이름 검색")
    with c2:
        season_filter = st.selectbox("시즌 필터", ["전체"] + sorted(source_df["시즌"].astype(str).unique().tolist(), key=season_sort_value, reverse=True))
    with c3:
        pos_filter = st.selectbox("포지션 필터", POSITION_OPTIONS)
    with c4:
        league_filter = st.selectbox("리그 필터", ["전체"] + sorted(source_df["리그"].unique().tolist()))

    team_filter = st.text_input("팀 이름 필터")
    min_minutes = st.slider("최소 출전시간", 0, int(source_df["출전시간"].max()), 0)
    min_goals = st.slider("최소 득점", 0, int(source_df["득점"].max()), 0)

    if keyword:
        filtered = filtered[filtered["선수명"].str.contains(keyword, case=False, na=False)]
    if season_filter != "전체":
        filtered = filtered[filtered["시즌"] == season_filter]
    if pos_filter != "전체":
        filtered = filtered[filtered["포지션그룹"] == pos_filter]
    if league_filter != "전체":
        filtered = filtered[filtered["리그"] == league_filter]
    if team_filter:
        filtered = filtered[filtered["소속팀"].str.contains(team_filter, case=False, na=False)]

    filtered = filtered[(filtered["출전시간"] >= min_minutes) & (filtered["득점"] >= min_goals)]

    st.write(f"검색 결과: **{len(filtered):,}명**")
    show_cols = ["선수명", "시즌", "리그", "소속팀", "포지션", "경기수", "출전시간", "득점", "도움", "패스성공률", "슈팅수", "태클수", "경기기여도"]
    st.dataframe(filtered[[c for c in show_cols if c in filtered.columns]], use_container_width=True, hide_index=True)

    if not filtered.empty:
        st.subheader("🏆 검색 결과 기준 TOP 20")
        rank_metric = st.selectbox("랭킹 지표 선택", ["경기기여도", "득점", "도움", "출전시간", "패스성공률", "태클수"])
        rank_source = filtered.copy()
        if rank_metric == "패스성공률":
            rank_source = rank_source[rank_source["패스성공률"].notna() & (rank_source["패스성공률"] > 0)]
        top = rank_source.sort_values(rank_metric, ascending=False).head(20)
        if top.empty:
            st.info("선택한 조건에서 해당 지표를 표시할 데이터가 없습니다.")
        else:
            fig = px.bar(top, x="선수명", y=rank_metric, color="소속팀", text=rank_metric)
            st.plotly_chart(fig, use_container_width=True)

    st.divider()
    st.subheader("🗓️ 직접 입력 경기 기록 조건 검색")
    if records_df.empty:
        st.info("직접 입력된 경기 기록이 없습니다.")
    else:
        r_filtered = records_df.copy()
        d1, d2, d3 = st.columns(3)
        with d1:
            start_date = st.date_input("시작일", value=records_df["경기날짜"].min().date())
        with d2:
            end_date = st.date_input("종료일", value=records_df["경기날짜"].max().date())
        with d3:
            result_filter = st.selectbox("경기 결과", ["전체"] + RESULT_OPTIONS)

        r_filtered = r_filtered[
            (r_filtered["경기날짜"].dt.date >= start_date)
            & (r_filtered["경기날짜"].dt.date <= end_date)
        ]

        if result_filter != "전체":
            r_filtered = r_filtered[r_filtered["경기결과"] == result_filter]

        st.dataframe(r_filtered, use_container_width=True, hide_index=True)


# =========================================================
# 10. 팀 리그 기록 비교
# =========================================================
elif menu == "🏟️ 팀 리그 기록 비교":
    st.subheader("🏟️ 팀 리그 기록 비교")

    st.markdown(
        """
        <div class="info-box">
        이 메뉴는 BeautifulSoup를 활용해 football-data.co.uk의 데이터 페이지에서 CSV 링크를 수집하고,
        선택한 시즌과 리그의 팀 경기 결과를 불러와 순위표와 팀 비교 분석을 제공합니다.
        </div>
        """,
        unsafe_allow_html=True
    )

    with st.expander("🔎 BeautifulSoup 수집 과정 확인", expanded=False):
        try:
            scraped_links = scrape_football_data_csv_links()
            st.success(f"BeautifulSoup로 CSV 관련 링크 {len(scraped_links):,}개를 수집했습니다.")
            st.dataframe(scraped_links.head(30), use_container_width=True, hide_index=True)
        except Exception as e:
            st.warning("BeautifulSoup 링크 수집 과정에서 오류가 발생했습니다. 직접 CSV URL 방식으로 분석은 계속 진행합니다.")
            st.write("오류 내용:", e)

    c1, c2 = st.columns(2)
    with c1:
        selected_team_season = st.selectbox("팀 데이터 시즌 선택", list(TEAM_SEASON_CODES.keys()), index=len(TEAM_SEASON_CODES) - 1)
    with c2:
        selected_team_league = st.selectbox("팀 데이터 리그 선택", list(TEAM_LEAGUE_CODES.keys()))

    season_code = TEAM_SEASON_CODES[selected_team_season]
    league_code = TEAM_LEAGUE_CODES[selected_team_league]

    try:
        team_match_df, team_data_url = load_team_match_data(season_code, league_code)
        team_table = make_team_standings(team_match_df)
    except Exception as e:
        st.error("팀 리그 데이터를 불러오지 못했습니다.")
        st.write("오류 내용:", e)
        st.stop()

    st.caption(f"팀 경기 데이터 출처: football-data.co.uk / {team_data_url}")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("참가 팀", len(team_table))
    m2.metric("경기 수", len(team_match_df))
    m3.metric("총 득점", int(team_match_df["총득점"].sum()))
    m4.metric("현재 1위", team_table.iloc[0]["팀"])

    st.subheader("🏆 팀 순위표")
    st.dataframe(team_table, use_container_width=True, hide_index=True)

    left, right = st.columns(2)
    with left:
        st.subheader("📊 상위권 승점 비교")
        fig = px.bar(team_table.head(10), x="팀", y="승점", color="팀", text="승점")
        st.plotly_chart(fig, use_container_width=True)
    with right:
        st.subheader("🥅 득점과 실점 관계")
        fig = px.scatter(team_table, x="득점", y="실점", size="승점", color="팀", hover_name="팀")
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("🆚 두 팀 비교")
    t_col1, t_col2 = st.columns(2)
    with t_col1:
        team1 = st.selectbox("첫 번째 팀", team_table["팀"].tolist(), index=0)
    with t_col2:
        team2 = st.selectbox("두 번째 팀", team_table["팀"].tolist(), index=1 if len(team_table) > 1 else 0)

    row1 = team_table[team_table["팀"] == team1].iloc[0]
    row2 = team_table[team_table["팀"] == team2].iloc[0]
    compare_team_df = pd.DataFrame({
        "지표": ["승점", "승", "무", "패", "득점", "실점", "득실차"],
        team1: [row1["승점"], row1["승"], row1["무"], row1["패"], row1["득점"], row1["실점"], row1["득실차"]],
        team2: [row2["승점"], row2["승"], row2["무"], row2["패"], row2["득점"], row2["실점"], row2["득실차"]],
    })
    st.dataframe(compare_team_df, use_container_width=True, hide_index=True)

    fig = px.bar(compare_team_df, x="지표", y=[team1, team2], barmode="group", title=f"{team1} vs {team2} 팀 기록 비교")
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("📈 선택 팀 경기별 득점·실점 추이")
    selected_log_team = st.selectbox("경기 흐름을 볼 팀", team_table["팀"].tolist())
    team_log = make_team_game_log(team_match_df, selected_log_team)
    st.dataframe(team_log, use_container_width=True, hide_index=True)
    if not team_log.empty:
        fig = px.line(team_log, x="날짜", y=["득점", "실점"], markers=True, title=f"{selected_log_team} 경기별 득점·실점")
        st.plotly_chart(fig, use_container_width=True)


# =========================================================
# 11. 데이터 가져오기 도우미
# =========================================================
elif menu == "📥 데이터 가져오기 도우미":
    st.subheader("📥 데이터 가져오기 도우미")

    st.markdown(
        """
        <div class="warn-box">
        이 프로젝트는 실시간 API 결제 없이, 공개 데이터셋을 기반으로 현 시점까지의 선수 통계를 불러오고
        이후 사용자가 직접 경기 기록을 입력하여 데이터를 갱신하는 구조입니다.
        </div>
        """,
        unsafe_allow_html=True
    )

    st.write("아래 링크에서 데이터셋을 다시 받을 수 있습니다.")

    st.link_button(
        "📦 Kaggle 2017-2025 5대 리그 선수 데이터 열기",
        "https://www.kaggle.com/datasets/emrey3lmaz/top-5-league-football-player-stats-2017-2025"
    )

    st.link_button(
        "⚽ Kaggle 2025-2026 선수 데이터 검색",
        "https://www.kaggle.com/search?q=football+players+stats+2025+2026"
    )

    st.subheader("📤 CSV 업로드")
    st.write("왼쪽 사이드바의 CSV 업로드 기능을 사용하면 파일을 `source_players.csv`로 저장하고 앱에서 자동 사용합니다.")

    st.subheader("📊 현재 데이터 상태")
    c1, c2, c3 = st.columns(3)
    c1.metric("원본 행 수", f"{len(source_df):,}")
    c2.metric("시즌 범위", f"{source_df['시즌'].min()} ~ {source_df['시즌'].max()}")
    c3.metric("컬럼 수", len(source_df.columns))

    st.dataframe(source_df.head(30), use_container_width=True, hide_index=True)


# =========================================================
# 12. 원본 데이터 확인
# =========================================================
elif menu == "📊 원본 데이터 확인":
    st.subheader("📊 원본 데이터 확인")

    st.write("정규화된 선수 통계 데이터입니다.")
    st.dataframe(source_df, use_container_width=True, hide_index=True)

    csv = source_df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button(
        "⬇️ 정리된 데이터 CSV 다운로드",
        data=csv,
        file_name="normalized_football_players.csv",
        mime="text/csv"
    )


