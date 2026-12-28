# -*- coding: utf-8 -*-
"""
이미지 인식 매크로 v2 - 회원가입 → 접속 → 캐릭터 생성 → 퀘스트
- [기본 시나리오 만들기]로 단계 틀을 만든 뒤, 각 단계에 버튼 이미지를 캡처해서 지정합니다.
- 아이디/비밀번호/캐릭터 이름은 반복마다 랜덤 생성, accounts.csv 에 기록됩니다.
- F10: 실행 / F8: 정지 / 마우스를 화면 왼쪽 위 끝으로 밀어도 정지
필요 패키지: pip install pynput mss opencv-python numpy
"""
import csv
import json
import os
import queue
import random
import re
import string
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

try:
    import cv2
    import mss
    import numpy as np
    from pynput import keyboard, mouse
except ImportError as e:
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror("패키지 없음", f"{e}\n\n명령 프롬프트에서:\npip install pynput mss opencv-python numpy")
    sys.exit(1)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.exists(os.path.join(BASE_DIR, "배포판.txt"))      # 친구 배포판 (linMmacro)
USER_IMG_DIR = os.path.join(BASE_DIR, "내그림")                    # 내 통장 이름 그림 등 (업데이트해도 안 지워짐)
IMG_DIR = os.path.join(BASE_DIR, "images")
ACCOUNTS_CSV = os.path.join(BASE_DIR, "accounts.csv")
APP_VERSION = "265"
AUTO_HOLD = 2.5      # AUTO 불빛이 깜빡여도 이 시간 안에 한 번이라도 켜져 보였으면 '켜짐'
S2_LOG_CSV = os.path.join(BASE_DIR, "시나리오2_기록.csv")
# 접속기 기준 그림이 '접속기를 화면 왼쪽 위(0,0)에 뒀을 때' 있던 자리 → 접속기를 옮겨도 좌표 클릭이 따라감
LAUNCHER_REF = {"01_회원가입버튼.png": (141, 437), "s2_idlabel.png": (108, 198)}
SRV_REF_RELOAD = (442, 292)      # 접속기 '서버 온라인' 옆 ↻ (기준 위치)
SCENARIOS = [("시나리오1 · 새 계정 만들기", "시나리오.json"), ("시나리오2 · 기존 계정 다이아 모으기", "시나리오2.json")]
if DIST:
    SCENARIOS = [("다이아 모으기 (출석·우편·통장 거래)", "시나리오2.json")]
SCENE_DIR = os.path.join(BASE_DIR, "장면캡처")
os.makedirs(IMG_DIR, exist_ok=True)

STEP_NAMES = {
    "click": "이미지 클릭",
    "click_if": "있으면 클릭",
    "place_client": "새 창 왼쪽 아래로",
    "touch_new": "화면 터치 (새 창 확인 후)",
    "hud_lv_check": "레벨 다시 확인 (게임 화면)",
    "wait_img": "이미지 대기",
    "type_id": "아이디 입력",
    "type_pw": "비밀번호 입력",
    "type_name": "캐릭터명 입력",
    "type_text": "글자 입력",
    "key": "키 누르기",
    "sleep": "대기",
    "check_error": "에러면 다시",
    "clear": "칸 비우기",
    "click_pos": "좌표 클릭",
    "watch": "규칙 반복",
    "smart": "스마트 재생",
}
IMAGE_STEPS = ("click", "click_if", "wait_img")
ERROR_SLOTS = [  # (키, 설명, 필수)
    ("image", "에러 메시지 ('알 수 없는 에러입니다')", True),
    ("ok_image", "성공 표시 (입장하기 버튼)", True),
    ("dismiss_image", "에러창 닫기 버튼 (있으면)", False),
]


def lap_transform_steps(steps, geom=True):
    """노트북용: 규칙의 '찾는 범위'·'누르는 자리'를 노트북 화면(UI 1.25배)에 맞게 바꾼 복사본"""
    import copy as _cp
    info = lap_info()
    imgs = info.get("imgs", {})
    fixed = info.get("fixed", {})
    K = float(info.get("k", LAP_K))

    recv = info.get("recv", {})
    if DIST:
        # 배포판: 통장 이름 그림은 친구가 찍은 것(내그림) → Pp 전용 설정은 빼고 위쪽 이름칸은 ⑤ 그림으로
        recv = dict(recv)
        recv["click"] = {k_: list(v_) for k_, v_ in DIST_RECV_CLICK.items()}   # 이름 바로 밑
        recv["name"] = ""
        recv["also_img"] = "마_ewfw선택됨.png"

    def spec(sp):
        if not isinstance(sp, dict):
            return
        if sp.get("image") in (recv.get("images") or []):
            # 노트북 다이아 받는 캐릭터(이름이 흰 글자) → 색 글자 비교 끄고 그 캐릭터 이름 그림으로
            sp["blue_text"] = False
            sp["threshold"] = float(recv.get("threshold", 0.75))
        if sp.get("dia_scale") and sp.get("image") in ("마_다이아.png", "마_다이아선택.png", "마_사용.png", "마_인벤.png"):
            # (소지품 30000 다이아 규칙 것만 — 다른 규칙의 '소지품 열려 있으면 안 함' 검사까지 넓히면 엉뚱한 데 맞아서 다 멈춤)
            # 소지품 30000 다이아 사용: 소지품 창은 1배일 수도 1.25배일 수도 → 두 크기 다, 찾는 범위 넉넉히
            sp["scales"] = [1.0, 0.97, 1.03, K, K * 0.97, K * 1.03]
            if sp.get("area"):
                a0, b0, a1, b1 = sp["area"]
                sp["area"] = [max(0, a0 - 140), max(66, b0 - 60), a1 + 120, b1 + 80]
            return
        if str(sp.get("image", "")).startswith("마_Choice"):
            # 거래창 소지품의 상자는 글자 배율과 상관없이 크기가 다를 수 있음 → 범위 없이 1배·1.25배 둘 다
            sp["area"] = None
            sp["scales"] = [1.0, K, K * 0.97, K * 1.03, 0.97, 1.03]
            sp["threshold"] = min(float(sp.get("threshold", 0.9)), 0.86)
            return
        e = imgs.get(sp.get("image", ""))
        if not geom:
            return          # 보통 글자(PC형) 640: 자리·범위는 PC 그대로
        if e is None:
            if sp.get("image") == "규_기준_타이틀.png":
                key = f"{int(sp.get('offset_x', 0))},{int(sp.get('offset_y', 0))}"
                if key in fixed:
                    sp["offset_x"], sp["offset_y"] = fixed[key]
            return
        k = float(e.get("k", K))
        if sp.get("area"):
            if e.get("pc") and e.get("lap"):
                (px, py), (lx, ly) = e["pc"], e["lap"]
                a0, b0, a1, b1 = sp["area"]
                m = 4
                sp["area"] = [int((a0 - px) * k + lx) - m, int((b0 - py) * k + ly) - m,
                              int((a1 - px) * k + lx) + m, int((b1 - py) * k + ly) + m]
            else:
                sp["area"] = None
        for kk in ("offset_x", "offset_y"):
            if sp.get(kk):
                sp[kk] = int(round(sp[kk] * k))

    def rule(r):
        if DIST and (str(r.get("memo", "")).startswith("좌측 '선택 대상' 탭 열기")
                     or str(r.get("memo", "")).startswith("선택 대상 탭 글자가 가려짐")):
            # 배포판: 통장 머리 위 이름이 이미 보이면 탭 열기 건너뛰고 바로 통장 클릭 (빨리)
            r["unless"] = list(r.get("unless") or []) + [{
                "image": "마_ewfw.png", "threshold": float(recv.get("threshold", 0.72)),
                "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}]
        _t = r.get("target")
        if isinstance(_t, dict) and _t.get("image") in (recv.get("images") or []) and recv.get("click"):
            # 노트북 받는 캐릭터: 닉네임 아래 머리 쪽을 누름 (안 되면 조금 더 아래 몸)
            _o = recv["click"].get("fb" if "몸 위쪽" in r.get("memo", "") else "main")
            if _o:
                _ck = 1.0 if geom else 1.0 / K        # 보통 글자면 큰 글자 기준 거리를 줄임
                _t["offset_x"], _t["offset_y"] = int(_o[0] * _ck), int(_o[1] * _ck)
            # 거래 메뉴가 다른 캐릭터 것으로 열려 있어도 받는 캐릭터를 눌러 선택을 바꿈
            # (메뉴 열림 = 그냥 안 누름 → 엉뚱한 캐릭터와 거래하던 문제)
            r["unless"] = [u for u in (r.get("unless") or [])
                           if u.get("image") not in ("s2_거래글자.png", "s2_거래글자2.png")]
            if recv.get("also_img"):
                # 이미 받는 캐릭터가 선택돼 있으면(위쪽 이름칸) 캐릭터를 또 누르지 않음
                r["unless"] = list(r.get("unless") or []) + [{
                    "image": recv["also_img"], "threshold": float(recv.get("also_thr", 0.8)),
                    "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}]
        _w = r.get("when")
        if isinstance(_w, dict) and _w.get("image") in (recv.get("drop_when") or []):
            r["lap_off"] = True    # 'ewfw' 글자로 찾는 규칙(선택 대상 목록·대상 이름칸) → 노트북 받는 캐릭터와 다름 → 안 씀
        if isinstance(r.get("also"), dict) and r["also"].get("image") in (recv.get("drop_also") or []):
            r["also"] = None       # 위쪽 대상 이름칸 확인은 'ewfw' 글자라 노트북 받는 캐릭터에는 안 맞음 → 생략
        if recv.get("also_img") and r.get("memo") in (recv.get("also_rules") or []):
            # 노트북: '선택 대상' 1번에 받는 캐릭터 이름이 있을 때만 거래 누름 (엉뚱한 캐릭터와 거래 방지)
            r["also"] = {"image": recv["also_img"], "threshold": float(recv.get("also_thr", 0.75)),
                         "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}
            r["also_grace"] = float(recv.get("also_grace", 8))
        if DIST and r.get("teleport") and isinstance(r.get("when"), dict) \
                and r["when"].get("image") == "지_지도제목지저성.png":
            r["when"]["threshold"] = 0.8      # 큰 화면에선 일치도가 0.88 정도
        if DIST and not r.get("need") and any(k in str(r.get("memo", "")) for k in ("선택 대상", "ewfw", "통장")):
            # 지저성 도착(미니맵 아래 '지저성 마을') 뒤에만: 선택 대상 탭 → 통장 클릭 → 거래
            r["need"] = {"image": "지_지저성마을지역.png", "threshold": 0.72, "pos": None, "radius": 0,
                         "offset_x": 0, "offset_y": 0}
        if DIST and "빙글빙글" in str(r.get("memo", "")) and not r.get("need"):
            # 통장 찾아 빙글빙글 도는 건 지저성 마을에 도착한 뒤에만 (지도 이동 중엔 안 걸음)
            r["need"] = {"image": "지_지저성마을지역.png", "threshold": 0.72, "pos": None, "radius": 0,
                         "offset_x": 0, "offset_y": 0}
        for kk in ("when", "target", "also", "pause_need"):
            spec(r.get(kk))
        if DIST and r.get("unless"):
            for u in r["unless"]:
                if u.get("image") in ("마_받는대상이름.png", "마_받는대상목록.png"):
                    u["image"] = "마_ewfw선택됨.png" if u["image"] == "마_받는대상이름.png" else "마_ewfw목록.png"
        if r.get("unless") and not big_tele_ready():
            # 노트북은 지저성 지도 이동을 안 씀 → 지도 그림 확인은 빼서 빠르게
            r["unless"] = [u for u in r["unless"] if not str(u.get("image", "")).startswith("지_")]
        for _sp in [r.get("when"), r.get("target")] + list(r.get("unless") or []):
            if isinstance(_sp, dict) and _sp.get("image") in (recv.get("images") or []):
                # 받는 캐릭터 이름: 게임 화면 전체에서 찾되, 아래 채팅 글자 칸은 지우고 찾음 (채팅에 같은 이름이 떠도 안 누름)
                _sp["area"] = list(recv.get("area") or [0, 40, 860, 500])
                _sp["mask"] = [list(m) for m in (recv.get("mask") or [[270, 325, 580, 420]])]
        if isinstance(_t, dict) and _t.get("image") in (recv.get("images") or []) and recv.get("walk"):
            # 받는 캐릭터가 멀리(화면 끝) 있으면 바로 누르지 않고 그쪽으로 한 걸음씩 다가감
            r["toward"] = dict(recv["walk"])
        for kk in ("unless", "pause_if"):
            for sp in r.get(kk) or []:
                spec(sp)
        for kk in ("blue_px", "gold_px_max"):
            if r.get(kk) and geom:
                v = r[kk]
                r[kk] = [int(round(x * K)) for x in v[:4]] + [int(round(v[4] * K * K))]

    out = []
    for st in steps:
        st = _cp.deepcopy(st)
        for grp in ("always", "assist"):
            for r in (st.get(grp) or {}).get("rules", []) or []:
                rule(r)
        for r in st.get("rules", []) or []:
            rule(r)
        if DIST:
            # 형 노트북 전용 규칙(게라드 옆 Pp 찾아 걷기, 데스크탑 받는 캐릭터 거래 취소)은 배포판에선 뺌
            def _keep(r):
                m = str(r.get("memo", ""))
                return not ("게라드 기준으로 Pp" in m or "데스크탑 받는 캐릭터" in m)
            for grp in ("always", "assist"):
                if isinstance(st.get(grp), dict) and st[grp].get("rules"):
                    st[grp]["rules"] = [r for r in st[grp]["rules"] if _keep(r)]
            if st.get("rules"):
                st["rules"] = [r for r in st["rules"] if _keep(r)]
        if st.get("type") in IMAGE_STEPS or st.get("type") == "check_error":
            spec(st)
        out.append(st)
    return out


def step_images(s):
    """단계가 쓰는 이미지 목록: [(키, 파일명, 필수)]"""
    if s["type"] in IMAGE_STEPS:
        return [("image", s.get("image", ""), True)]
    if s["type"] == "check_error":
        return [(k, s.get(k, ""), req) for k, _, req in ERROR_SLOTS]
    if s["type"] == "smart":
        out = [(f"item{k}", it.get("image", ""), True) for k, it in enumerate(s.get("items", []))
               if it["type"] in IMAGE_STEPS]
        for n, rs in enumerate(smart_rule_sets(s)):
            for i, r in enumerate(rs):
                for k, sp in rule_specs(r):
                    out.append((f"set{n}_{i}_{k}", sp.get("image", ""), True))
        return out
    if s["type"] == "watch":
        out = []
        for i, r in enumerate(s.get("rules", [])):
            for k, sp in rule_specs(r):
                out.append((f"rule{i}_{k}", sp.get("image", ""), True))
        if s.get("end_image"):
            out.append(("end_image", s["end_image"], True))
        return out
    return []


# ---------- 규칙 반복: 규칙 = [보이면] + [누를 것] + [건너뜀...] ----------
def spec(image="", threshold=0.8):
    return {"image": image, "threshold": threshold, "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}


def norm_rule(r):
    """예전 형식(image 하나) → 새 형식으로"""
    if "when" not in r:
        w = None
        if "image" in r:
            w = spec(r.get("image", ""), r.get("threshold", 0.8))
            for k in ("pos", "radius", "offset_x", "offset_y"):
                if k in r:
                    w[k] = r[k]
        r["when"] = w
    r.setdefault("target", None)
    r.setdefault("unless", [])
    r.setdefault("use_click_at", False)
    r.setdefault("click_at", None)
    r.setdefault("hold_key", "")
    r.setdefault("hold_sec", 1.0)
    r.setdefault("clicks", 1)
    r.setdefault("cooldown", 1.5)
    r.setdefault("finish", False)
    r.setdefault("memo", "")
    r.setdefault("max_tries", 0)          # 이 횟수만큼 눌러도 진행 안 되면
    r.setdefault("fallback_at", None)     # → 이 좌표를 눌러 이동
    r.setdefault("fallback_use_walk", False)  # (또는 같은 조건의 '걷기' 규칙 좌표 사용)
    r.setdefault("fallback_times", 2)
    r.setdefault("max_fires", 0)       # 0 = 무제한 (예: 뽑기는 1)
    r.setdefault("after_rule", "")     # 이 이름의 규칙이 먼저 실행된 뒤에만
    for k in ("image", "threshold", "pos", "radius", "offset_x", "offset_y"):
        r.pop(k, None)
    return r


def rule_specs(r):
    norm_rule(r)
    out = []
    if r["when"]:
        out.append(("when", r["when"]))
    if r["target"]:
        out.append(("target", r["target"]))
    out += [(f"unless{j}", u) for j, u in enumerate(r["unless"])]
    return out


def rule_missing(r):
    norm_rule(r)
    miss = [k for k, sp in rule_specs(r) if not img_exists(sp.get("image", ""))]
    if r["use_click_at"] and not r["click_at"]:
        miss.append("좌표")
    if r["max_tries"] > 0 and not r["fallback_at"] and not r["fallback_use_walk"]:
        miss.append("막히면 이동 좌표")
    return miss


def rule_ready(r, templates):
    """그림이 다 있는 규칙만 실행 (없는 건 건너뜀)"""
    for _, sp in rule_specs(r):
        if sp.get("image", "") not in templates:
            return False
    if r.get("use_click_at") and not r.get("click_at"):
        return False
    return True


def new_rule(memo, when="", target=None, unless=(), click_at=False, cooldown=1.5, clicks=1, finish=False,
             when_thr=0.8):
    return {"memo": memo, "when": spec(when, when_thr) if when is not None else None,
            "target": spec(target) if target else None, "unless": [spec(u) for u in unless],
            "use_click_at": click_at, "click_at": None, "hold_key": "", "hold_sec": 1.0,
            "clicks": clicks, "cooldown": cooldown, "finish": finish}


def default_assist():
    """스마트 재생이 막혔을 때 쓰는 도움 규칙 (다음 동작이 한참 안 보일 때만)"""
    return {"memo": "막혔을 때 도움 규칙", "after": 8.0,
            "rules": [new_rule("'퀘스트 지역으로 이동하시겠습니까?' → 확인", "규_이동확인문구.png", cooldown=2),
                      new_rule("퀘스트가 [완료] 아니면 → 첫 줄 한 번 더 클릭", "규_퀘스트탭.png",
                               unless=["규_완료.png", "규_대화끝내기.png"], cooldown=15)]}


def default_always():
    """스마트 재생 중 '보이면 바로' 처리하는 규칙 (막힘과 상관없이)"""
    return {"memo": "항상 규칙",
            "rules": [new_rule("'퀘스트 버튼을 눌러주세요' → 퀘스트 [메인] 클릭", "규_퀘스트버튼안내.png",
                               target="규_메인.png", cooldown=3)]}


def smart_rule_sets(s):
    return [(s.get("always") or {}).get("rules", []), (s.get("assist") or {}).get("rules", [])]


def new_watch():
    return {"type": "watch", "memo": "퀘스트 진행 (규칙 반복)",
            "rules": [new_rule("대화 끝내기 → 클릭", "규_대화끝내기.png"),
                      new_rule("퀘스트 첫 줄 [완료] → 그 줄 클릭", "규_완료.png")],
            "end_image": "", "max_minutes": 30, "idle_seconds": 90, "after_click": 0.8}


# ---------- 기본 시나리오 ----------
def img(memo, image, t="click", timeout=20, threshold=0.85):
    return {"type": t, "memo": memo, "image": image, "timeout": timeout,
            "threshold": threshold, "clicks": 1, "offset_x": 0, "offset_y": 0}


# 캡처가 막힌 창(회원가입/로그인) 안의 단계 → 좌표 클릭으로 바꿀 대상
PROTECTED_TO_POS = {
    "02_가입_아이디칸.png": "가입창 아이디 칸",
    "03_가입_비밀번호칸.png": "가입창 비밀번호 칸",
    "03b_가입_비밀번호확인칸.png": "가입창 비밀번호 확인 칸",
    "04_가입하기버튼.png": "가입하기 버튼",
    "06_로그인_아이디칸.png": "로그인 아이디 칸",
    "07_로그인_비밀번호칸.png": "로그인 비밀번호 칸",
    "08_접속하기버튼.png": "접속하기·게임 추가 실행 버튼",
}


def pos_step(memo):
    return {"type": "click_pos", "x": None, "y": None, "clicks": 1, "memo": memo}


def pos_missing(s):
    return s["type"] == "click_pos" and (s.get("x") is None or s.get("y") is None)


CLEAR = {"type": "clear", "memo": "남아있는 내용 전체 삭제", "count": 30}

DEFAULT_SCENARIO = [
    img("회원가입 버튼", "01_회원가입버튼.png", timeout=60),
    {"type": "sleep", "seconds": 1.5, "memo": "회원가입 창 뜨는 시간"},
    pos_step("가입창 아이디 칸"),
    CLEAR,
    {"type": "type_id", "memo": "랜덤 아이디"},
    pos_step("가입창 비밀번호 칸"),
    CLEAR,
    {"type": "type_pw", "memo": "랜덤 비밀번호"},
    pos_step("가입창 비밀번호 확인 칸"),
    CLEAR,
    {"type": "type_pw", "memo": "비밀번호 확인 (같은 값)"},
    pos_step("가입하기 버튼"),
    {"type": "sleep", "seconds": 2.0, "memo": "가입 처리 기다림"},
    {"type": "key", "key": "enter", "memo": "가입완료 팝업 닫기 (없으면 이 단계 삭제)"},
    pos_step("로그인 아이디 칸"),
    CLEAR,
    {"type": "type_id", "memo": "방금 만든 아이디"},
    pos_step("로그인 비밀번호 칸"),
    CLEAR,
    {"type": "type_pw", "memo": "방금 만든 비밀번호"},
    pos_step("접속하기·게임 추가 실행 버튼"),
    img("'화면을 터치해주세요' 글자", "09_화면터치.png", timeout=180, threshold=0.75),
    img("우측 상단 메뉴(≡) 버튼", "14a_메뉴.png", timeout=30),
    img("게임 해상도", "14b_게임해상도.png"),
    img("1280 x 720", "14c_1280x720.png"),
    img("저장", "14d_저장.png"),
    img("사신 선택", "11_사신.png", timeout=60),
    img("확인 버튼", "12_확인버튼.png"),
    img("캐릭터 이름 칸", "13_캐릭터이름칸.png"),
    CLEAR,
    {"type": "type_name", "memo": "랜덤 캐릭터명 (한글)"},
    img("캐릭터명 확인 버튼", "13b_캐릭터명_확인.png"),
    {"type": "check_error", "memo": "이름 생성 실패면 새 이름으로 다시",
     "image": "13c_에러메시지.png", "ok_image": "14e_입장하기_720.png",
     "dismiss_image": "13d_에러_닫기.png", "goto_image": "13_캐릭터이름칸.png",
     "timeout": 20, "threshold": 0.85, "max_retries": 10},
    img("입장하기 버튼", "14e_입장하기_720.png", timeout=30),
    img("[퀘스트] 첫 퀘스트 버튼 — 실제 진행에 맞게 수정/추가", "15_퀘스트.png", timeout=120),
]


# ---------- 랜덤 생성 ----------
# ---------- accounts.csv: 레벨 + 날짜별 출석(Y/N) ----------
ACC_BASE = ["생성시각", "아이디", "비밀번호", "캐릭터명", "결과", "레벨", "마지막접속"]
_ACC_LOCK = threading.Lock()


def _today_col():
    # 게임 하루는 오전 5시에 바뀜 → 새벽 0~5시는 아직 '어제' 칸
    return time.strftime("%m/%d", time.localtime(game_day_start()))


def acc_table_load():
    """accounts.csv → (머리줄, 줄들). 예전 형식(5칸)도 '레벨' 칸을 붙여서 맞춤"""
    if not os.path.exists(ACCOUNTS_CSV):
        return list(ACC_BASE), []
    with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
        rows = [r for r in csv.reader(f) if r and any(c.strip() for c in r)]
    if not rows:
        return list(ACC_BASE), []
    if rows[0][:2] == ["생성시각", "아이디"]:
        head, body = rows[0], rows[1:]
    else:
        head, body = list(ACC_BASE[:5]), rows
    if len(head) < 6 or head[5] != "레벨":
        head = head[:5] + ["레벨"] + head[5:]
        body = [(r + [""] * 5)[:5] + [""] + r[5:] for r in body]
    if len(head) < 7 or head[6] != "마지막접속":
        head = head[:6] + ["마지막접속"] + head[6:]
        body = [(r + [""] * 6)[:6] + [""] + r[6:] for r in body]
    body = [r + [""] * (len(head) - len(r)) for r in body]
    return head, _acc_merge(head, body)


def _acc_merge(head, body):
    """같은 아이디 줄이 여러 개면 한 줄로 합침
    (생성시각 = 처음 것 / 비번·캐릭터명·결과·레벨 = 마지막에 적힌 것 / 마지막접속 = 제일 늦은 것 / 날짜 칸 = 하나라도 Y면 Y)"""
    out, idx = [], {}
    for r in body:
        k = r[1].strip()
        if not k or k not in idx:
            if k:
                idx[k] = len(out)
            out.append(list(r))
            continue
        m = out[idx[k]]
        for c in (2, 3, 4, 5):
            if r[c].strip():
                m[c] = r[c]
        if _parse_ts(r[6]) > _parse_ts(m[6]):
            m[6] = r[6]
        for c in range(7, len(head)):
            if head[c] in ("유효", "순번", "담당"):
                if r[c]:
                    m[c] = r[c]
            elif r[c] == "Y":
                m[c] = "Y"
    return out


def _signup_step_no(steps=None):
    """'가입하기' 버튼 누르는 단계 번호 (1부터) / 모르면 11"""
    for i, st in enumerate(steps or []):
        m = st.get("memo", "")
        if "가입하기" in m and "접속" not in m:
            return i + 1
    return 11


def _signup_not_done(result, steps=None):
    """결과 글에서 '가입하기'까지 못 간 게 확실하면 True (완료·레벨 있는 건 False)"""
    if not result or "완료" in result:
        return False
    nums = [int(x) for x in re.findall(r"(\d+)단계", result)]
    if not nums:
        return False
    last = nums[-1]
    sn = _signup_step_no(steps)
    if "실패" in result:
        return last <= sn          # 가입하기 단계에서 실패한 것도 가입 안 됨
    return last < sn               # 가입하기 누르기 전에 멈춤


def acc_set_valid(acc_id, v):
    """accounts.csv '유효' 칸 (N이면 시나리오2에서 뺌) — 칸이 없으면 맨 뒤에 만듦"""
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            if "유효" not in head:
                head.append("유효")
                for r in body:
                    r.append("")
            ci = head.index("유효")
            for r in body:
                if r[1] == acc_id:
                    r[ci] = v
            acc_table_save(head, body)
    except Exception:
        pass


def acc_restore_unlisted(ids):
    """뺄계정.txt로 뺐던 계정이 이제 목록에 없으면 → 버린계정.csv에서 accounts.csv로 되돌림 (순번은 맨 뒤)"""
    bp = os.path.join(BASE_DIR, "버린계정.csv")
    if not os.path.exists(bp):
        return
    try:
        with _ACC_LOCK:
            with open(bp, encoding="utf-8-sig") as f:
                rows = [r for r in csv.reader(f) if r]
            if not rows:
                return
            bh, bb = rows[0], rows[1:]
            back = [r for r in bb if len(r) > 1 and r[-1] == "뺄계정.txt에 적음" and r[1].strip() not in ids]
            if not back:
                return
            head, body = acc_table_load()
            have = {r[1].strip() for r in body}
            ni = head.index("순번") if "순번" in head else None
            di = head.index("담당") if "담당" in head else None
            mx = max([_int_or(r[ni], 0) for r in body] + [0]) if ni is not None else 0
            for r in back:
                if r[1].strip() in have:
                    continue
                nr = (r[:7] + [""] * 7)[:7] + [""] * (len(head) - 7)
                if ni is not None:
                    mx += 1
                    nr[ni] = str(mx)
                if di is not None and len(r) > 7:
                    nr[di] = r[7]
                body.append(nr)
            acc_table_save(head, body)
            keep = [r for r in bb if r not in back]
            with open(bp, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows([bh] + keep)
        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + "♻ 뺄계정.txt에서 지워짐 → accounts.csv로 되돌림: "
                    + ", ".join(r[1] for r in back) + " (순번 맨 뒤)\n")
    except Exception:
        pass


def acc_drop_listed():
    """뺄계정.txt(깃으로 같이 받음)에 적힌 아이디 → accounts.csv에서 빼고 버린계정.csv로 옮김
    반환: 뺄 아이디 모음 (대기열에서도 건너뜀)"""
    ids = set()
    try:
        with open(os.path.join(BASE_DIR, "뺄계정.txt"), encoding="utf-8-sig") as f:
            for ln in f:
                ln = ln.split("#")[0].strip()
                if ln:
                    ids.add(ln.split()[0].split(",")[0])
    except Exception:
        pass
    acc_restore_unlisted(ids)
    if not ids or not os.path.exists(ACCOUNTS_CSV):
        return ids
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            gone = [r for r in body if r[1].strip() in ids]
            if not gone:
                return ids
            keep = [r for r in body if r[1].strip() not in ids]
            acc_table_save(head, keep)
            bp = os.path.join(BASE_DIR, "버린계정.csv")
            new = not os.path.exists(bp)
            with open(bp, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(head[:7] + ["원래PC", "버린이유"])
                di = head.index("담당") if "담당" in head else None
                for r in gone:
                    w.writerow(r[:7] + [r[di] if di is not None else "", "뺄계정.txt에 적음"])
        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + "🗑 뺄계정.txt → accounts.csv에서 뺌: "
                    + ", ".join(r[1] for r in gone) + " (버린계정.csv로 옮김)\n")
    except Exception:
        pass
    return ids


LAST_NO_TXT = None   # BASE_DIR 정해진 뒤 채움


def _last_no_path():
    return os.path.join(BASE_DIR, "마지막순번.txt")


def last_no_load():
    """마지막으로 한 순번 (없으면 0) — 오늘(05시 기준)이 아니면 0 (새 날은 1번부터)"""
    try:
        v = open(_last_no_path(), encoding="utf-8").read().split()
        if not DIST and len(v) > 2 and float(v[2]) != game_day_start():
            return 0, ""            # (배포판은 하루 기준 없음 → 날이 바뀌어도 마지막 순번 이어서)
        return int(v[0]), (v[1] if len(v) > 1 else "")
    except Exception:
        return 0, ""


def last_no_day():
    try:
        v = open(_last_no_path(), encoding="utf-8").read().split()
        return float(v[2]) if len(v) > 2 else None
    except Exception:
        return None


def last_no_save(no, acc_id):
    try:
        with open(_last_no_path(), "w", encoding="utf-8") as f:
            f.write(f"{no} {acc_id} {int(game_day_start())}")
    except Exception:
        pass


def acc_renumber_by_access():
    """순번 다시 매기기: 가장 오래 접속 안 한 캐릭터가 1번 (캐릭터 없는 계정은 맨 뒤) — 담당은 그대로"""
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            if "순번" not in head or not body:
                return False
            ni = head.index("순번")
            order = sorted(range(len(body)), key=lambda i: (
                0 if body[i][5].strip() else 1,            # 레벨 기록 없는 계정(캐릭터 없음)은 맨 뒤
                0 if _parse_ts(body[i][6]) > 0 else 1, _parse_ts(body[i][6]), _parse_ts(body[i][0]), i))
            for n, i in enumerate(order, 1):
                body[i][ni] = str(n)
            body = [body[i] for i in order]
            acc_table_save(head, body)
        try:
            with open(_last_no_path(), "w", encoding="utf-8") as f:
                f.write(f"0 - {int(game_day_start())}")
        except Exception:
            pass
        return True
    except Exception:
        return False


def _int_or(v, d):
    try:
        return int(str(v).strip())
    except Exception:
        return d


def acc_assign_no(acc_id, owner=""):
    """새로 만든 계정에 순번(맨 뒤 번호) / 담당 붙이기 — 칸이 있을 때만"""
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            if "순번" not in head:
                return
            ni = head.index("순번")
            di = head.index("담당") if "담당" in head else None
            mx = max([_int_or(r[ni], 0) for r in body] + [0])
            ch = False
            for r in body:
                if r[1] == acc_id:
                    if not r[ni].strip():
                        r[ni] = str(mx + 1)
                        ch = True
                    if di is not None and owner and not r[di].strip():
                        r[di] = owner
                        ch = True
            if ch:
                acc_table_save(head, body)
    except Exception:
        pass


def acc_set_result(acc_id, text):
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            for r in body:
                if r[1] == acc_id:
                    r[4] = text
            acc_table_save(head, body)
    except Exception:
        pass


def game_day_start():
    """게임 하루 시작 = 오전 5시 (지금이 새벽 5시 전이면 어제 5시)"""
    now = time.localtime()
    t = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 5, 0, 0, 0, 0, -1))
    if time.time() < t:
        t -= 86400
    return t


def _parse_ts(v):
    # 엑셀로 열었다 저장하면 초가 빠지거나 '/'로 바뀜 → 여러 모양 다 읽기
    for fm in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return time.mktime(time.strptime((v or "").strip(), fm))
        except Exception:
            pass
    return 0.0


def acc_done_today(acc_id):
    """오늘(05시 이후) 이미 만들었거나 접속했거나, 오늘 출석 Y면 True"""
    if test_mode() or DIST:
        return False                # 테스트 모드 / 배포판: 하루 제한 없음 (05시 기준 안 씀) → 한 계정도 다시 함
    try:
        head, body = acc_table_load()
        b = game_day_start()
        col = _today_col()
        ci = head.index(col) if col in head else None
        for r in body:
            if r[1] == acc_id:
                if _parse_ts(r[0]) >= b or _parse_ts(r[6]) >= b:
                    return True
                if ci is not None and r[ci] == "Y":
                    return True
        return False
    except Exception:
        return False


def test_mode():
    """테스트 모드: 매크로 폴더에 테스트.txt 가 있으면 → 계정 기록(엑셀) 안 씀 · 05시 기다림 없음"""
    return os.path.exists(os.path.join(BASE_DIR, "테스트.txt"))


_TEST_DROP = ("보낼 다이아 0 → 클라이언트 X", "숫자판 MAX 후 0 → 다이아 없음", "(거래창 + 다이아 0)")


def test_steps(steps):
    """테스트 모드: 다이아가 0이어도 끄지 않고 거래까지 끝까지 해 봄 (이미 받은 계정으로 다시 시험)"""
    if not test_mode():
        return steps
    for st in steps:
        if st.get("type") == "smart":
            for rs in smart_rule_sets(st):
                rs[:] = [r for r in rs if not any(k in str(r.get("memo", "")) for k in _TEST_DROP)]
    return steps


def acc_table_save(head, body, force=False):
    if test_mode() and not force:
        return                      # 테스트 모드: accounts.csv 안 고침
    tmp = ACCOUNTS_CSV + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(body)
    os.replace(tmp, ACCOUNTS_CSV)


def acc_ensure_today():
    """오늘 날짜 칸(예: 12/17)이 없으면 만들고 모든 계정을 N으로"""
    with _ACC_LOCK:
        try:
            head, body = acc_table_load()
            col = _today_col()
            try:
                with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
                    old_head = next(csv.reader(f), [])
            except Exception:
                old_head = []
            if col not in head:
                head.append(col)
                for r in body:
                    r.append("N")
            if head != old_head and (body or os.path.exists(ACCOUNTS_CSV)):
                acc_table_save(head, body)       # 새 칸(레벨·마지막접속·오늘 날짜)이 생겼으면 저장
            return True
        except Exception:
            return False


def _deep_blue_mask(bgr):
    """진한 파란 글자(혈맹원 이름 등)만 흰색인 흑백 그림"""
    h = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = (h[..., 0] >= 95) & (h[..., 0] <= 125) & (h[..., 1] >= 120) & (h[..., 2] >= 120)
    return (m * 255).astype(np.uint8)


RECV_NAME_IMGS = ("마_ewfw.png", "마_ewfw2.png", "마_ewfw3.png", "마_ewfw목록.png", "s2_ewfw대상.png",
                  "마_ewfw선택됨.png", "s2_ewfw선택됨.png")


def user_img(nm):
    """내그림에 찍어 둔 그림 경로 (640 창이면 640에서 찍은 것 먼저) · 없으면 None"""
    cands = ([_N640_ALIAS.get(nm, nm)[:-4] + "_640.png"] if res_small() else []) + [nm]
    for c in cands:
        q = os.path.join(USER_IMG_DIR, c)
        if os.path.isfile(q):
            return q
    return None


def _is_deep_blue_name(name):
    """배포판: 찍은 통장 이름이 진한 파란 글자인지 (그러면 글자 색만 뽑아서 비교)"""
    try:
        p = user_img(name)
        if not p:
            return False
        im = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
        d = int((_deep_blue_mask(im) > 0).sum())
        return d >= 30 and d > int((_blue_text_mask(im) > 0).sum())
    except Exception:
        return False


def _is_white_name(name):
    """배포판: 찍은 통장 이름이 흰 글자인지 (하늘색·진한 파랑이 거의 없음)"""
    try:
        p = user_img(name)
        if not p:
            return False
        im = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
        b = int((_blue_text_mask(im) > 0).sum()) + int((_deep_blue_mask(im) > 0).sum())
        g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        w = int((g > 150).sum())
        return b < 12 and w >= 15
    except Exception:
        return False


DIST_DROP = ()        # (빼는 규칙 없음 — '선택 대상' 탭은 지저성 도착 뒤에만: 규칙의 need 로 막음)


def dist_drop_steps(steps):
    """배포판: DIST_DROP 에 적은 규칙은 안 씀"""
    if not DIST or not DIST_DROP:
        return steps
    import copy as _cp
    steps = _cp.deepcopy(steps)

    def keep(r):
        return not str(r.get("memo", "")).startswith(DIST_DROP)
    for st in steps:
        for grp in ("always", "assist"):
            if isinstance(st.get(grp), dict) and st[grp].get("rules"):
                st[grp]["rules"] = [r for r in st[grp]["rules"] if keep(r)]
        if st.get("rules"):
            st["rules"] = [r for r in st["rules"] if keep(r)]
        for it in st.get("items", []) or []:
            if isinstance(it, dict) and it.get("rules"):
                it["rules"] = [r for r in it["rules"] if keep(r)]
    return steps


DIST_RECV_CLICK = {"main": (0, 22), "fb": (0, 32)}     # 배포판 통장 클릭: 이름 가운데에서 아래로 (머리·어깨)


def dist_name_steps(steps):
    """배포판: 통장 이름이 진한 파란 글자면 → 배경 빼고 글자 색만으로 찾기 (뒤 배경이 바뀌어도 찾음)"""
    if not DIST:
        return steps
    deep = {n for n in RECV_NAME_IMGS if _is_deep_blue_name(n)}
    white = {n for n in RECV_NAME_IMGS if n not in deep and _is_white_name(n)}
    import copy as _cp
    steps = _cp.deepcopy(steps)

    def fix(sp):
        if isinstance(sp, dict) and sp.get("image") in RECV_NAME_IMGS and not LAPTOP and not sp.get("scales"):
            # 보통 글자(1.00배) 계정: 통장 이름 그림이 큰 글자(1.25배)에서 찍혔을 수 있음 → 두 크기 다 찾음
            # (선택 대상 목록에 통장이 떠도 그림이 커서 못 찾고 주변 탐색만 계속 누르던 것)
            sp["scales"] = [1.0, 0.8, 0.85, 0.9, 0.95, 1.05, 1.1, 1.18, 1.25]
        if isinstance(sp, dict) and sp.get("image") in deep:
            sp["deep_blue"] = True
            sp["blue_text"] = False
            sp["threshold"] = min(float(sp.get("threshold", 0.8)), 0.6)
        elif isinstance(sp, dict) and sp.get("image") in white:
            # 통장 이름이 흰 글자(하늘색 아님) → 하늘색 글자만 보는 비교를 끄고 그림 그대로 비교
            sp["blue_text"] = False
            sp["threshold"] = 0.75

    def rule(r):
        _t = r.get("target")
        if str(r.get("memo", "")).startswith("ewfw 캐릭터 클릭") and isinstance(_t, dict):
            # 통장 캐릭터: 이름 바로 밑(머리·어깨)을 누름 — 더 아래(발밑)를 누르면 땅이 눌려서 그쪽으로 걸어감
            _t["offset_x"], _t["offset_y"] = DIST_RECV_CLICK["fb" if "몸 위쪽" in r["memo"] else "main"]
        for kk in ("when", "target", "also", "pause_need", "need"):
            fix(r.get(kk))
        for kk in ("unless", "pause_if"):
            for sp in r.get(kk) or []:
                fix(sp)
    for st in steps:
        for grp in ("always", "assist"):
            for r in (st.get(grp) or {}).get("rules", []) or []:
                rule(r)
        for r in st.get("rules", []) or []:
            rule(r)
        fix(st)
        _dist_search_rules(st)
    return steps


def _dist_search_rules(st):
    """배포판 통장 찾기: 땅에 있는 캐릭터를 누르지 않음 (근처 NPC가 눌리고, 두 번 누르면 공격해서 꼬임)
    → 왼쪽 '주변 탐색' 버튼 → '선택 대상' 목록에 주변 캐릭터들이 뜸 → 그중 통장 이름을 누름(1번으로 올라옴) → 거래"""
    import copy as _cp
    rules = (st.get("always") or {}).get("rules")
    if st.get("type") != "smart" or not rules or not img_exists("마_주변탐색.png"):
        return
    lst = next((r for r in rules if str(r.get("memo", "")).startswith("선택 대상 목록의 ewfw")), None)
    if lst is None:
        return
    # 땅 위 캐릭터 누르기·찾으며 걷기 규칙은 뺌
    rules[:] = [r for r in rules if not (str(r.get("memo", "")).startswith("ewfw 캐릭터 클릭")
                                         or "빙글빙글" in str(r.get("memo", "")) or "쪽으로 걷기" in str(r.get("memo", "")))]
    # 목록 어느 줄에 있어도 통장 이름을 누름 (누르면 1번으로 올라오고 거래 메뉴가 뜸)
    lst["when"]["area"] = [0, 130, 260, 470]
    lst["cooldown"] = 3
    # 다른 캐릭터가 1번으로 선택돼 있으면 위쪽에 거래 메뉴(친구·파티·…·거래)가 떠 있음 → 그래도 목록의 통장을 눌러야 함
    # (전엔 거래 메뉴가 보이면 목록을 안 눌러서, 통장이 3번에 있어도 그대로 멈춤)
    _menu = ("마_거래링.png", "s2_거래글자.png", "s2_거래글자2.png")
    lst["unless"] = [u for u in (lst.get("unless") or []) if u.get("image") not in _menu]
    if any(r.get("memo", "").startswith("통장 찾기: 왼쪽 '주변 탐색'") for r in rules):
        return
    def sp(img, thr=0.85, area=None):
        d = {"image": img, "threshold": thr, "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}
        if area:
            d["area"] = area
        return d
    srch = _cp.deepcopy(lst)
    srch.update({
        "memo": "통장 찾기: 왼쪽 '주변 탐색' 버튼 → 선택 대상에 주변 캐릭터 목록",
        "when": dict(sp("마_주변탐색.png", 0.72, [0, 250, 90, 480]),
                     scales=[0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0, 1.05, 1.1]),
        "target": None, "clicks": 1, "cooldown": 6, "max_fires": 6, "no_confirm": True,
        "idle_after": 4,       # 먼저 '선택 대상' 탭 목록에서 찾고, 4초 동안 아무것도 못 누르면(목록에 통장 없음) 주변 탐색
        "unless": [sp("마_ewfw목록.png", 0.85, [0, 130, 260, 470]), sp("마_개인거래.png"), sp("마_숫자판MAX.png"),
                   sp("규_대화끝내기.png"), sp("지_지도.png"), sp("마_인벤.png", 0.85, [552, 344, 633, 419]),
                   sp("마_ewfw선택됨.png", 0.8, [352, 38, 476, 72])],   # 위쪽 '선택된 대상' 이름칸만 (범위 없으면 땅 위 통장 이름에 맞아서 주변 탐색을 안 누름)
    })
    rules.insert(rules.index(lst), srch)


_TRADE_FAST = ("거래창: A 잠금", "받는 창(B): 잠금", "거래창: A 거래", "받는 창(B): 거래")


def _name_has_tail(raw, cx, cy, w, h):
    """찾은 통장 이름(가운데 cx,cy · 크기 w,h) 바로 오른쪽에 같은 색 글자가 더 붙어 있는지
    (통장 '덕후' 그림이 부캐 '덕후48'의 앞부분에도 맞음 → 뒤에 숫자·글자가 붙어 있으면 다른 캐릭터)
    · 이름 칸에서 가장 밝은 글자 색을 재고, 오른쪽 숫자 2개 폭에 그 색이 이름만큼 있으면 '뒤에 더 있음'"""
    try:
        bgr = np.ascontiguousarray(raw[:, :, :3]).astype(np.int16)
        H, W = bgr.shape[:2]
        x0, x1 = int(cx - w / 2), int(cx + w / 2)
        y0, y1 = int(cy - h / 2), int(cy + h / 2)
        tx0, tx1 = x1 + 1, min(W, x1 + 1 + max(8, int(h * 1.1)))
        if y0 < 0 or y1 > H or x0 < 0 or tx1 - tx0 < 4:
            return False
        nm = bgr[y0:y1, x0:x1]
        g = nm.sum(axis=2)
        txt = nm[g >= np.percentile(g, 80)]
        if len(txt) < 6:
            return False
        col = np.median(txt, axis=0)                       # 이름 글자 색
        fn = float((np.abs(nm - col).max(axis=2) < 32).mean())
        mt = np.abs(bgr[y0:y1, tx0:tx1] - col).max(axis=2) < 32
        cols = int((mt.sum(axis=0) >= 2).sum())
        return float(mt.mean()) >= fn * 0.5 and cols >= 3
    except Exception:
        return False


def _blue_text_mask(bgr):
    """하늘색 글자(캐릭터 이름) 부분만 흰색인 흑백 그림"""
    h = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = (h[..., 0] >= 90) & (h[..., 0] <= 115) & (h[..., 1] >= 30) & (h[..., 1] <= 170) & (h[..., 2] >= 170)
    return (m * 255).astype(np.uint8)


def acc_update(acc_id, level=None, attend=None, touched=False, name=None):
    """그 계정 줄의 레벨 / 오늘 출석(Y) 바꾸기"""
    with _ACC_LOCK:
        try:
            head, body = acc_table_load()
            col = _today_col()
            if col not in head:
                head.append(col)
                for r in body:
                    r.append("N")
            ci = head.index(col)
            changed = False
            for r in body:
                if r[1] == acc_id:
                    if level is not None:
                        r[5] = str(level)
                    if attend is not None:
                        r[ci] = "Y" if attend else "N"
                    if touched:
                        r[6] = time.strftime("%Y-%m-%d %H:%M:%S")
                    if name:
                        r[3] = name
                    changed = True
            if changed:
                acc_table_save(head, body)
            return changed
        except Exception:
            return False


def acc_attended_today(acc_id):
    try:
        head, body = acc_table_load()
        col = _today_col()
        if col not in head:
            return False
        ci = head.index(col)
        return any(r[1] == acc_id and r[ci] == "Y" for r in body)
    except Exception:
        return False


def _used_ids():
    try:
        with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
            return {r[1].strip() for r in csv.reader(f) if len(r) > 1}
    except Exception:
        return set()


def gen_id(prefix, length):
    pool = string.ascii_lowercase + string.digits
    body_len = length - len(prefix)
    used = _used_ids()
    for _ in range(50):
        first = "" if prefix else random.choice(string.ascii_lowercase)
        rest = "".join(random.choice(pool) for _ in range(body_len - len(first)))
        if rest and not any(c.isdigit() for c in rest):
            rest = rest[:-1] + random.choice(string.digits)     # 숫자 1개 이상 → 남과 겹칠 확률 줄임
        cand = prefix + first + rest
        if cand not in used:
            return cand
    return cand


def gen_pw(length):
    # 대문자·소문자·숫자 최소 1개씩 포함 (복잡도 규칙 대비)
    must = [random.choice(string.ascii_uppercase), random.choice(string.ascii_lowercase),
            random.choice(string.digits)]
    pool = string.ascii_letters + string.digits
    chars = must + [random.choice(pool) for _ in range(length - 3)]
    random.shuffle(chars)
    return "".join(chars)


def gen_name_en(length):
    s = "".join(random.choice(string.ascii_lowercase) for _ in range(length))
    return s.capitalize()


# 캐릭터명: 있을 법한 한국어 단어 (롤 챔피언·만화 캐릭터 한글 이름·상호·물건·자연 등)
KR_WORDS = """
아리 티모 야스오 가렌 럭스 징크스 베인 아칼리 리븐 제드 카타리나 이즈리얼 애쉬 케이틀린 다리우스
갈리오 그레이브즈 나미 소나 쓰레쉬 블리츠 말파이트 람머스 아무무 애니 진 세나 루시안 요네 사일러스
세트 비에고 그웬 아펠리오스 카이사 자야 라칸 바드 탈리야 오른 녹턴 워윅 우디르 피오라 카밀
나루토 사스케 카카시 이타치 루피 조로 상디 우솝 쵸파 나미 로빈 고쿠 베지터 오공 크리링 피콜로
코난 짱구 도라에몽 진구 퉁퉁이 이누야샤 탄지로 젠이츠 이노스케 렌고쿠 카구라 긴토키 강백호 서태웅
채치수 정대만 송태섭 둘리 고길동 또치 희동이 하니 홍길동 일지매 임꺽정 전우치 손오공 저팔계 사오정
백두산 한라산 지리산 설악산 금강산 독도 제주 부산 강릉 여수 경주 전주 춘천 목포 통영 안동
컴퓨터 기계 카드 페브리즈 삼다수 새우깡 초코파이 빼빼로 꼬깔콘 박카스 비타민 바나나우유 맛동산 홈런볼
붕어빵 호떡 떡볶이 순대 김밥 라면 짜장면 짬뽕 탕수육 치킨 피자 햄버거 냉면 비빔밥 불고기 갈비
호랑이 다람쥐 고양이 강아지 너구리 여우 늑대 곰돌이 토끼 거북이 펭귄 독수리 까치 참새 고래 상어
번개 천둥 바람 구름 하늘 바다 은하수 별빛 달빛 햇살 무지개 소나기 눈꽃 단풍 벚꽃 해바라기
냉장고 세탁기 선풍기 자전거 오토바이 기차 버스 택시 비행기 우산 연필 지우개 공책 가방 시계 안경
장군 대장 선장 기사 마법사 도사 무사 검객 궁수 사냥꾼 대장장이 농부 어부 요리사 의사 박사
감자 고구마 옥수수 당근 수박 참외 딸기 포도 사과 귤 복숭아 자두 앵두 호박 오이 마늘
""".split()


def gen_name(length=6):
    """한국어 캐릭터명 (2~6글자): 단어 하나 또는 두 단어 붙이기"""
    for _ in range(30):
        a = random.choice(KR_WORDS)
        if random.random() < 0.6:
            b = random.choice(KR_WORDS)
            if b != a and 2 <= len(a) + len(b) <= 6:
                return a + b
        if 2 <= len(a) <= 6 and random.random() < 0.3:
            return a
    return random.choice([w for w in KR_WORDS if 2 <= len(w) <= 6])


def gen_id_kr():
    """아이디: ajrwn + 숫자 3자리 + 영어 1자리 (겹치지 않게)"""
    used = _used_ids()
    for _ in range(200):
        cand = "ajrwn" + "".join(random.choice(string.digits) for _ in range(3)) + random.choice(string.ascii_lowercase)
        if cand not in used:
            return cand
    return cand


# ---------- 이미지 (한글 경로 지원) ----------
# 노트북용: 게임 UI가 1.25배 크게 나와서 그림·좌표를 따로 씀 (images_노트북 폴더 + _좌표.json)
LAPTOP = False
IMG_DIR_LAP = os.path.join(BASE_DIR, "images_노트북")
LAP_K = 1.25


def set_laptop(on):
    global LAPTOP
    if bool(on) != LAPTOP:
        LAPTOP = bool(on)
        _CTPL.clear()


def lap_info():
    """노트북 그림별 위치 정보 {그림: {"pc": [x,y], "lap": [x,y], "k": 배율}} + 고정 좌표"""
    global _LAPINFO
    try:
        return _LAPINFO
    except NameError:
        pass
    try:
        with open(os.path.join(IMG_DIR_LAP, "_좌표.json"), encoding="utf-8") as f:
            _LAPINFO = json.load(f)
    except Exception:
        _LAPINFO = {}
    return _LAPINFO


# 게임 창 가로가 이보다 크면 800x450이 아님 → 해상도 바꾸기 시도 (800x450 창은 가로 818~890)
RES_FIX_W = 920
# 이보다 작아도 800x450이 아님 (640x360 등) → 800x450으로 바꿈
RES_MIN_W = 770


def res_small():
    """배포판: 게임 창을 800x450으로 씀 (기본 — 노트북·형 PC와 같은 방식). 해상도.txt에 640 이라고 쓸 때만 640x360"""
    if not DIST:
        return False
    try:
        return open(os.path.join(BASE_DIR, "해상도.txt"), encoding="utf-8").read().strip() == "640"
    except Exception:
        return False


SMALL = False      # 이번 실행이 640x360 모드인지
GS = 1.0           # 그림·좌표 배율 (640x360 = 800x450의 0.8배)


GS_FIXED = False   # 실제 게임 창에서 배율을 재서 맞췄는지


def set_small(on):
    global SMALL, GS, GS_FIXED, SMALL_NORMAL
    SMALL = bool(on)
    if not SMALL:
        SMALL_NORMAL = False
    GS = 0.8 if SMALL else 1.0
    GS_FIXED = False
    _CTPL.clear()
    try:
        _ALT_TPL.clear()
    except NameError:
        pass


def calibrate_small(rect, log=None):
    """640x360 창에서 늘 보이는 버튼(메뉴·소지품·레벨)으로 그림 배율을 재서 맞춤 (0.68~1.02)"""
    global GS, GS_FIXED
    if not SMALL or GS_FIXED or not rect:
        return False
    try:
        with mss.mss() as sct:
            box = {"left": int(rect[0]), "top": int(rect[1]), "width": int(rect[2] - rect[0]), "height": int(rect[3] - rect[1])}
            g = cv2.cvtColor(np.array(sct.grab(box)), cv2.COLOR_BGRA2GRAY)
    except Exception:
        return False
    per = []
    # 노트북형(큰 글자)은 노트북용 그림이 있는 버튼만으로 잼 (레벨 숫자는 그림이 따로 없어서 빼고)
    for nm in ("마_메뉴버튼.png", "마_소지품버튼.png", "마_메뉴X.png") + (() if LAPTOP else ("규_HUD레벨80.png",)):
        p = img_path(nm)
        if not os.path.isfile(p):
            continue
        raw = cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        b1 = (0.0, None)
        # 버튼이 있는 곳만: 메뉴·소지품·X = 오른쪽 위 / 레벨 = 왼쪽 위
        H_, W_ = g.shape[:2]
        sub = g[:int(H_ * 0.4), :int(W_ * 0.35)] if nm.startswith("규_HUD") else g[:int(H_ * 0.4), int(W_ * 0.5):]
        for i in range(35):
            sc = 0.68 + i * 0.01
            t = cv2.resize(raw, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
            if t.shape[0] >= sub.shape[0] or t.shape[1] >= sub.shape[1]:
                continue
            v = float(cv2.minMaxLoc(cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED))[1])
            if v > b1[0]:
                b1 = (v, sc)
        if b1[1] is not None:
            per.append((b1[0], b1[1], nm))
    good = sorted([x for x in per if x[0] >= 0.82], reverse=True)
    pick = None
    for a in good:
        agree = [x for x in good if abs(x[1] - a[1]) <= 0.05]
        if len(agree) >= 2:
            pick = (max(x[0] for x in agree), sum(x[1] for x in agree) / len(agree), "+".join(x[2][:-4] for x in agree))
            break
    if pick is None and good and good[0][0] >= 0.93:
        pick = good[0]
    best = pick or (max([x[0] for x in per] or [0.0]), None, " / ".join(f"{x[2][:-4]} {x[1]:.2f}·{x[0]:.2f}" for x in per))
    if best[1] is None:
        if log:
            log(f"640 그림 배율 재기: 아직 못 맞춤 ({best[2]})")
        return False
    GS, GS_FIXED = round(best[1], 2), True
    _CTPL.clear()
    try:
        with open(os.path.join(BASE_DIR, "그림배율.txt"), "w", encoding="utf-8") as f:
            f.write(str(GS))
    except Exception:
        pass
    if log:
        log(f"640 그림 배율 맞춤: {GS} (점수 {best[0]:.2f} · {best[2]}) → 다음부터 이 배율로 찾음")
    return True


def set_small_normal(on):
    global SMALL_NORMAL
    SMALL_NORMAL = bool(on) and SMALL
    _CTPL.clear()


def res_name():
    return "640x360" if SMALL else "800x450"


def res_wrong(w):
    """새 게임 창 가로(제목줄·옆줄 포함)로 봐서 맞는 해상도가 아니면 True"""
    if SMALL:
        return w >= 740 or w < 600          # 640x360 창 = 가로 약 656
    return w >= RES_FIX_W or w < RES_MIN_W


# 640x360 모드에서 0.8배로 줄여서 찾는 그림 = 게임 화면 안 그림만 (접속기·제목줄·해상도 설정판은 그대로)
_GAME_PREFIX = ("규_", "마_", "지_", "받_", "노_", "s2_", "09_", "11_", "12_", "13", "14e_", "s1_이름", "서버끊김")
_NOSCALE = {"규_기준_타이틀.png", "s2_idlabel.png", "s2_loginfail.png", "s2_loginok.png", "s2_이미실행.png",
            "마_게임종료문구.png"}     # '게임을 종료하시겠습니까?' = 에뮬레이터 창 → 게임 해상도와 상관없이 크기 그대로


def game_img(name):
    return name not in _NOSCALE and name not in _N640 and name.startswith(_GAME_PREFIX)


_SMALL_SC = {}      # 640: 그림별로 잘 맞은 배율 기억
UI_K = {"k": 1.0}  # 640: 이 PC 게임 안 UI 크기 (1.0 / 1.25) — 출석·우편 때 확인
CAP_DIR_NAME = "클릭캡처" if DIST else "장면캡처_수동"    # 손으로 누를 때 화면 저장 폴더
_ALT_TPL = {}


def _alt_small_tpl(name):
    """640에서 딴 그림(_640)이 있는 것의 '원래 그림을 0.8배로 줄인 것' (다른 PC용 예비)"""
    if name in _ALT_TPL:
        return _ALT_TPL[name]
    t = None
    try:
        for d in (USER_IMG_DIR, IMG_DIR, IMG_DIR_LAP):
            q = os.path.join(d, name)
            if os.path.isfile(q):
                t = gs_img(name, cv2.imdecode(np.fromfile(q, np.uint8), cv2.IMREAD_GRAYSCALE), q)
                break
    except Exception:
        t = None
    _ALT_TPL[name] = t
    return t


_BIG_TPL = {}


def _big_tpl(name):
    """큰 UI PC(친구 PC)에서 직접 딴 그림 (이름_640b.png) — 없으면 None"""
    if name in _BIG_TPL:
        return _BIG_TPL[name]
    t = None
    try:
        q = os.path.join(IMG_DIR, name[:-4] + "_640b.png") if name.endswith(".png") else ""
        if q and os.path.isfile(q):
            t = cv2.imdecode(np.fromfile(q, np.uint8), cv2.IMREAD_GRAYSCALE)
    except Exception:
        t = None
    _BIG_TPL[name] = t
    return t


_N640 = {"규_NPC버튼_640.png", "규_HUD80_640.png"}     # 640x360 화면에서 찍은 그림 (800 창이면 1.25배로)
SMALL_NORMAL = False   # 640인데 게임 글자가 '보통'(PC형) → 노트북 그림은 0.64배, PC 그림 우선


def gs_img(name, img, path=""):
    if img is None:
        return img
    if name in _N640 or (path and path.endswith("_640.png")):
        return img if SMALL else cv2.resize(img, None, fx=1.25, fy=1.25, interpolation=cv2.INTER_LINEAR)
    if SMALL and game_img(name):
        k = GS
        if SMALL_NORMAL and path and os.path.normcase(os.path.abspath(path)).startswith(
                os.path.normcase(os.path.abspath(IMG_DIR_LAP))):
            k = GS / LAP_K           # 노트북(큰 글자)에서 찍은 그림 → 보통 글자 640에 맞게
        return cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    return img


_TB, _LB = 31, 8     # 장면 좌표: 창 제목줄 높이 · 옆 테두리 (이건 해상도 바뀌어도 그대로)


def gs_xy(x, y):
    """장면(창 왼쪽 위 기준) 좌표 → 640x360 창 좌표"""
    return _LB + (x - _LB) * GS, _TB + (y - _TB) * GS


def char_center():
    x, y = gs_xy(*CHAR_CENTER)
    return int(x), int(y)


ANIM_SKIP_XY = (46, 48)     # 입장 애니메이션 넘기기: 게임 창 왼쪽 위(내 초상화 쪽) · 장면 좌표(800 기준)


def _game_seen_specs():
    """게임 화면이 보인다 = NPC 버튼 또는 왼쪽 위 레벨 80 (초상화 그림은 바뀌어도 80 숫자는 그대로)"""
    return [{"image": n, "threshold": 0.82, "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}
            for n in ("규_NPC버튼_640.png", "규_HUD80_640.png") if img_exists(n)]


def dist_anim_steps(steps):
    """배포판: '입장 애니메이션 → 클릭' 규칙 = 게임 화면(NPC 버튼·레벨 80)이 보이면 안 누르고, 누를 땐 왼쪽 위"""
    if not DIST:
        return steps
    for st in steps:
        if st.get("type") != "smart":
            continue
        for rs in smart_rule_sets(st):
            for r in rs:
                if not str(r.get("memo", "")).startswith("입장 애니메이션"):
                    continue
                t = r.get("target")
                if isinstance(t, dict) and t.get("image") == "규_기준_타이틀.png":
                    # 게임 화면 맨 왼쪽 위 구석 (제목줄 '리니지M' 글자 기준: 왼쪽 52 · 아래 23)
                    t["offset_x"], t["offset_y"] = -52, 23
                r["memo"] = "입장 애니메이션 → 게임 화면 맨 왼쪽 위 구석 클릭 (NPC 버튼·Lv80 보이면 안 누름)"
                r["unless"] = list(r.get("unless") or []) + _game_seen_specs()
    return steps


# 640 창에서 버튼 자리는 거의 고정 (게임 화면 기준, 형 PC 640 사진에서 잰 가운데 자리)
# → 그 자리 둘레만 보고, 그림은 덜 엄하게 봄 (PC마다 살짝 다르게 나와도 누름)
FIX640 = {"마_출석체크.png": (534, 84), "마_우편함.png": (560, 132), "마_우편함2.png": (561, 132),
          "마_모두받기.png": (546, 328), "마_모두받기2.png": (546, 328), "마_메뉴X.png": (622, 18),
          # 통장 선택 → 거래 메뉴 · 거래창 · 숫자판
          "s2_선택대상탭.png": (108, 74), "마_ewfw선택됨.png": (324, 18), "s2_ewfw선택됨.png": (324, 18),
          "s2_거래글자.png": (358, 52), "s2_거래글자2.png": (361, 51), "마_개인거래.png": (277, 56),
          "마_숫자판MAX.png": (379, 137), "s2_숫자0.png": (323, 229), "마_A잠금.png": (286, 326),
          "마_A거래.png": (378, 326), "노_거래창X.png": (614, 56)}
FIX640_THR = 0.62
FIXED_DONE_RULES = ("출석 보상 창 → 닫기(ESC)", "메뉴 → 출석체크", "메뉴(≡) 열기", "메뉴(≡) 열기 (우편함)",
                    "메뉴 → 우편함", "우편함: 모두 받기", "우편함 끝 → 닫기")


def small_steps(steps):
    """640x360 모드: 단계·규칙 안의 좌표(누를 곳 옮김·찾는 범위 등)를 0.8배로"""
    if not SMALL:
        return steps
    steps = json.loads(json.dumps(steps, ensure_ascii=False))

    def box(b):
        if not isinstance(b, (list, tuple)) or len(b) != 4:
            return b
        x0, y0 = gs_xy(b[0], b[1])
        x1, y1 = gs_xy(b[2], b[3])
        return [int(x0), int(y0), int(round(x1)), int(round(y1))]

    def walk(o):
        if isinstance(o, list):
            for v in o:
                walk(v)
            return
        if not isinstance(o, dict):
            return
        img = o.get("image", "")
        if isinstance(img, str) and img in FIX640:
            cx, cy = FIX640[img]
            sx, sy = cx + 6, cy + 36                  # 게임 화면 → 창 왼쪽 위 기준 (테두리·제목줄)
            try:
                _t = imread_gray(img_path(img))
                hw, hh = _t.shape[1] // 2 + 35, _t.shape[0] // 2 + 30
            except Exception:
                hw, hh = 60, 45
            o["area"] = [sx - hw, sy - hh, sx + hw, sy + hh]   # 버튼 자리 둘레만 (그림 크기 + 여유)
            o["threshold"] = min(float(o.get("threshold", 0.85)), FIX640_THR + (0.2 if img == "마_모두받기2.png" else 0))
            o["_fix640"] = True
        if isinstance(img, str) and img in RECV_NAME_IMGS and img_path(img).endswith("_640.png"):
            try:
                _c = cv2.imdecode(np.fromfile(img_path(img), np.uint8), cv2.IMREAD_COLOR)
                _d = int((_deep_blue_mask(_c) > 0).sum())
                _b = int((_blue_text_mask(_c) > 0).sum())
                if _d >= 15 and _d > _b:
                    o["deep_blue"], o["blue_text"] = True, False       # 진한 파란 이름
                    o["threshold"] = min(float(o.get("threshold", 0.8)), 0.6)
                elif _b >= 15:
                    o["blue_text"], o["deep_blue"] = True, False       # 하늘색 이름 → 글자 색만 비교
                    o["threshold"] = min(float(o.get("threshold", 0.8)), 0.7)
            except Exception:
                pass
        if "offset_x" in o or "offset_y" in o:
            if isinstance(img, str) and img and not game_img(img):
                if img == "규_기준_타이틀.png":
                    ox, oy = float(o.get("offset_x", 0)), float(o.get("offset_y", 0))
                    if oy + 16 > _TB:
                        # 제목 글자 기준으로 게임 화면 안을 누름 → 게임 화면 좌표라 0.8배
                        nx, ny = gs_xy(ox + 60, oy + 16)
                        o["offset_x"], o["offset_y"] = round(nx - 60, 1), round(ny - 16, 1)
                    elif ox > 300:
                        # 제목줄 오른쪽(X 등): 640 창 실측 (800에서 731,6 → 640에서 514,-7)
                        o["offset_x"], o["offset_y"] = ox - 177, oy - 13
            else:
                o["offset_x"] = round(float(o.get("offset_x", 0)) * GS, 1)
                o["offset_y"] = round(float(o.get("offset_y", 0)) * GS, 1)
        if "area" in o and not o.get("_fix640"):
            o["area"] = box(o["area"])
        if isinstance(o.get("red_area"), list) and len(o["red_area"]) >= 4:
            # 빨간 점 확인 범위 = 찾은 그림 가운데 기준 → 0.8배
            o["red_area"] = [int(round(v * GS)) for v in o["red_area"][:4]] + o["red_area"][4:]
        if isinstance(o.get("mask"), list):
            o["mask"] = [box(b) for b in o["mask"]]
        if isinstance(o.get("roi_box"), list) and len(o["roi_box"]) == 4:
            b = o["roi_box"]
            o["roi_box"] = [b[0], b[1], int(b[2] * GS), int(b[3] * GS)]
        for k in ("field_dx", "field_dy"):
            if k in o:
                o[k] = round(float(o[k]) * GS, 1)
        tw = o.get("toward")
        if isinstance(tw, dict):
            if isinstance(tw.get("center"), list):
                cx, cy = gs_xy(tw["center"][0] + 60, tw["center"][1] + 16)
                tw["center"] = [int(cx - 60), int(cy - 16)]
            for k in ("near", "step"):
                if k in tw:
                    tw[k] = float(tw[k]) * GS
            if isinstance(tw.get("avoid"), list):
                tw["avoid"] = [v * GS for v in tw["avoid"]]
        cir = o.get("circle")
        if isinstance(cir, dict) and "r" in cir:
            cir["r"] = float(cir["r"]) * GS
        for v in o.values():
            if isinstance(v, (dict, list)):
                walk(v)
    walk(steps)
    return steps

# 게임 창(제목줄 포함) 왼쪽 위 기준 내 캐릭터 자리 = 게임 화면 한가운데
CHAR_CENTER = (405, 250)

_UI_NAMES = ("마_소지품버튼.png", "s2_거래글자.png", "마_메뉴버튼.png", "마_우편함.png", "s2_선택대상탭.png", "규_AUTO.png")


def detect_ui_size(small=False, rect=None):
    """지금 화면의 리니지M 글자 크기: '큼'(노트북형, 1.25배) / '보통'(PC형) / None(게임 화면이 안 보여 모름)"""
    try:
        with mss.mss() as sc:
            if rect:
                g = cv2.cvtColor(np.array(sc.grab({"left": int(rect[0]), "top": int(rect[1]),
                                                   "width": int(rect[2] - rect[0]), "height": int(rect[3] - rect[1])})),
                                 cv2.COLOR_BGRA2GRAY)
            else:
                g = cv2.cvtColor(np.array(sc.grab(sc.monitors[0])), cv2.COLOR_BGRA2GRAY)
        pc = big = 0
        for n in _UI_NAMES:
            a_ = cv2.imdecode(np.fromfile(os.path.join(IMG_DIR, n), np.uint8), cv2.IMREAD_GRAYSCALE)
            b_ = cv2.imdecode(np.fromfile(os.path.join(IMG_DIR_LAP, n), np.uint8), cv2.IMREAD_GRAYSCALE)
            if a_ is None or b_ is None:
                continue
            if small:
                # 640x360 창: 둘 다 0.72~0.88배로 줄여서 제일 잘 맞는 것끼리 비교 (작은 창은 점수가 낮게 나옴)
                def _bs(t_):
                    return max(float(cv2.minMaxLoc(cv2.matchTemplate(
                        g, cv2.resize(t_, None, fx=k_, fy=k_, interpolation=cv2.INTER_LINEAR), cv2.TM_CCOEFF_NORMED))[1])
                        for k_ in (0.72, 0.76, 0.8, 0.84, 0.88))
                va, vb = _bs(a_), _bs(b_)
                if max(va, vb) >= 0.78 and abs(va - vb) >= 0.04:
                    if va > vb:
                        pc += 1
                    else:
                        big += 1
                continue
            va = float(cv2.minMaxLoc(cv2.matchTemplate(g, a_, cv2.TM_CCOEFF_NORMED))[1])
            vb = float(cv2.minMaxLoc(cv2.matchTemplate(g, b_, cv2.TM_CCOEFF_NORMED))[1])
            if max(va, vb) >= 0.85 and abs(va - vb) >= 0.08:
                if va > vb:
                    pc += 1
                else:
                    big += 1
        if big >= 2 and big > pc:
            return "큼"
        if pc >= 2 and pc > big:
            return "보통"
    except Exception:
        pass
    return None


TELE_IMGS = ("지_지저성마을지역.png", "지_목록지저성.png", "지_지도제목지저성.png", "지_이동하기.png",
             "지_지도.png", "지_아덴대륙.png")


def big_tele_ready():
    """배포판 큰 글자 화면: 큰 화면용 지도 그림이 다 있으면 지저성 지도 이동도 함"""
    # 지도 화면은 큰 글자 PC도 크기가 같음 → 지도 그림은 PC 것 그대로, '지저성 마을' 지역 글자만 큰 화면용
    return DIST and os.path.isfile(os.path.join(IMG_DIR_LAP, "지_지저성마을지역.png"))


def newwin_spot():
    if res_small():
        return "통장옆"          # 640 창: 새 창은 모니터 위쪽 · 통장 창 옆
    if DIST:
        return "왼쪽아래"        # 배포판 800: 새 창은 항상 모니터 왼쪽 아래 (통장 창과 안 겹치게)
    """새 게임 창 자리 설정: '왼쪽아래'(기본) / '통장옆'"""
    try:
        v = open(os.path.join(BASE_DIR, "새창자리.txt"), encoding="utf-8").read().strip()
        return "통장옆" if v == "통장옆" else "왼쪽아래"
    except Exception:
        return "통장옆" if res_small() else "왼쪽아래"     # 640x360이면 기본 = 위쪽 통장 옆


def ui_size_saved():
    try:
        v = open(os.path.join(BASE_DIR, "화면크기.txt"), encoding="utf-8").read().strip()
        if v:
            return v
    except Exception:
        pass
    # 아직 못 쟀으면 모니터 해상도로: 가로 1920 이하(FHD) → 게임 글자 큼 / 2560(QHD) 이상 → 보통
    try:
        if sys.platform == "win32":
            w = ctypes.windll.user32.GetSystemMetrics(0)
            try:
                # 모니터 여러 개면 통장 창이 있는 모니터 기준
                v = open(os.path.join(BASE_DIR, "받는창위치.txt"), encoding="utf-8").read().strip().split(",")
                px, py = int(v[0]) + 200, int(v[1]) + 100
                with mss.mss() as sc:
                    m = next((m for m in sc.monitors[1:] if m["left"] <= px < m["left"] + m["width"]
                              and m["top"] <= py < m["top"] + m["height"]), None)
                if m:
                    w = m["width"]
            except Exception:
                pass
            return "큼" if w <= 2000 else "보통"
    except Exception:
        pass
    return ""


_N640_ALIAS = {"마_ewfw2.png": "마_ewfw.png", "마_ewfw3.png": "마_ewfw.png"}


def img_path(name):
    if SMALL and name and name.endswith(".png") and not name.endswith("_640.png"):
        # 640 창: 640에서 직접 찍은 그림(이름_640.png)이 있으면 그걸 먼저 (통장 이름은 내그림 → 기본 그림 순)
        st = _N640_ALIAS.get(name, name)[:-4] + "_640.png" if name in RECV_NAME_IMGS else name[:-4] + "_640.png"
        for d in ((USER_IMG_DIR, IMG_DIR) if name in RECV_NAME_IMGS else (IMG_DIR,)):
            q = os.path.join(d, st)
            if os.path.isfile(q):
                return q
    if name:
        u = os.path.join(USER_IMG_DIR, name)
        if os.path.isfile(u):
            return u                  # 내가 찍은 그림(통장 이름 등)이 먼저
    if LAPTOP and name:
        q = os.path.join(IMG_DIR_LAP, name)
        if os.path.isfile(q):
            return q
    if SMALL_NORMAL and name and not os.path.isfile(os.path.join(IMG_DIR, name)):
        q = os.path.join(IMG_DIR_LAP, name)       # 노트북 폴더에만 있는 그림(통장 이름 등)
        if os.path.isfile(q):
            return q
    p = os.path.join(IMG_DIR, name)
    if name and not os.path.isfile(p):
        # 압축을 풀다 images\images 처럼 한 겹 더 들어간 경우도 찾기
        for sub in ("images", os.path.join("images", "images")):
            q = os.path.join(IMG_DIR, sub, name)
            if os.path.isfile(q):
                return q
    return p


def img_exists(name):
    """이름이 비어 있으면 '없음' (폴더 자체를 있다고 착각하지 않도록)"""
    return bool(name) and os.path.isfile(img_path(name))


def imread_gray(path):
    if not os.path.isfile(path):
        return None
    return gs_img(os.path.basename(path), cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE), path)


_CTPL = {}


def foreground_rect():
    """지금 앞에 떠 있는 창의 위치 (윈도우만) → (left, top, right, bottom) 또는 None"""
    if sys.platform != "win32":
        return None
    try:
        import ctypes.wintypes as wt
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        rc = wt.RECT()
        if hwnd and ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return rc.left, rc.top, rc.right, rc.bottom
    except Exception:
        pass
    return None


# 노트북용: 게임 메뉴판 같은 일부 화면이 1.25배 크게 나옴 → 기본 크기로 못 찾으면 이 배율로 한 번 더
EXTRA_SCALES = []
# 1.25배로 다시 찾는 건 '메뉴판·출석·우편' 그림만 (다른 그림까지 하면 엉뚱한 곳을 누름)
EXTRA_SCALE_IMAGES = {"마_출석체크.png", "마_우편함.png", "마_우편함2.png", "규_메뉴창.png", "마_출석보상창.png",
                      "마_모두받기.png", "마_모두받기2.png", "마_우편창.png", "s2_getall.png", "s2_mail.png"}


def load_color_tpl(name):
    """색 비교용 컬러 그림 (한 번만 읽음)"""
    if name not in _CTPL:
        path = img_path(name)
        _CTPL[name] = gs_img(name, cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
                             if os.path.isfile(path) else None, path)
    return _CTPL[name]


def imwrite(path, image):
    ok, buf = cv2.imencode(".png", image)
    if ok:
        buf.tofile(path)


def find_in_rect(tpl, threshold, rect):
    l, t, r, b = rect
    with mss.mss() as s:
        mon = s.monitors[0]
        l, t = max(l, mon["left"]), max(t, mon["top"])
        r, b = min(r, mon["left"] + mon["width"]), min(b, mon["top"] + mon["height"])
        if r - l < tpl.shape[1] or b - t < tpl.shape[0]:
            return None, None, 0.0
        shot = np.array(s.grab({"left": l, "top": t, "width": r - l, "height": b - t}))
    g = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
    res = cv2.matchTemplate(g, tpl, cv2.TM_CCOEFF_NORMED)
    _, maxv, _, loc = cv2.minMaxLoc(res)
    if maxv >= threshold:
        h, w = tpl.shape[:2]
        return l + loc[0] + w // 2, t + loc[1] + h // 2, maxv
    return None, None, maxv


def find_best_for_window(tpl, threshold, rect, pt, strict=False):
    """화면 전체에서 맞는 곳을 모두 찾고: 그 창 범위 안 → 없으면 pt(앞에서 누른 곳)에 가장 가까운 것"""
    with mss.mss() as s:
        mon = s.monitors[0]
        shot = np.array(s.grab(mon))
    g = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
    if tpl.shape[0] > g.shape[0] or tpl.shape[1] > g.shape[1]:
        return None, None, 0.0
    res = cv2.matchTemplate(g, tpl, cv2.TM_CCOEFF_NORMED)
    h, w = tpl.shape[:2]
    best = float(res.max())
    cands = []
    for _ in range(12):
        _, mv, _, loc = cv2.minMaxLoc(res)
        if mv < threshold:
            break
        cands.append((mon["left"] + loc[0] + w // 2, mon["top"] + loc[1] + h // 2, mv))
        res[max(0, loc[1] - h):loc[1] + h, max(0, loc[0] - w):loc[0] + w] = -1
    if not cands:
        return None, None, best
    if rect:
        inside = [c for c in cands if rect[0] <= c[0] <= rect[2] and rect[1] <= c[1] <= rect[3]]
        if inside:
            return inside[0]
        if strict:
            return None, None, best        # 새 창 안에 없으면 다른 창 것은 절대 안 누름
    if pt is None:
        return cands[0]
    c = min(cands, key=lambda c: (c[0] - pt[0]) ** 2 + (c[1] - pt[1]) ** 2)
    return c


def find_near(tpl, threshold, cx, cy, radius):
    """녹화 위치(cx, cy = 이미지 중심 예상 위치) 주변 ±radius 안에서만 찾기.
    (x, y, 점수) — 못 찾으면 x, y = None"""
    h, w = tpl.shape[:2]
    with mss.mss() as s:
        v = s.monitors[0]
        left = max(v["left"], int(cx - w // 2 - radius))
        top = max(v["top"], int(cy - h // 2 - radius))
        right = min(v["left"] + v["width"], int(cx + w - w // 2 + radius))
        bottom = min(v["top"] + v["height"], int(cy + h - h // 2 + radius))
        if right - left < w or bottom - top < h:
            return None, None, 0.0
        shot = np.array(s.grab({"left": left, "top": top, "width": right - left, "height": bottom - top}))
    area = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
    res = cv2.matchTemplate(area, tpl, cv2.TM_CCOEFF_NORMED)
    _, maxv, _, loc = cv2.minMaxLoc(res)
    if maxv >= threshold:
        return left + loc[0] + w // 2, top + loc[1] + h // 2, maxv
    return None, None, maxv


def find_on_screen(tpl, threshold):
    with mss.mss() as s:
        mon = s.monitors[0]
        shot = np.array(s.grab(mon))
    screen = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
    if tpl.shape[0] > screen.shape[0] or tpl.shape[1] > screen.shape[1]:
        return None, None, 0.0
    res = cv2.matchTemplate(screen, tpl, cv2.TM_CCOEFF_NORMED)
    _, maxv, _, loc = cv2.minMaxLoc(res)
    if maxv >= threshold:
        h, w = tpl.shape[:2]
        return mon["left"] + loc[0] + w // 2, mon["top"] + loc[1] + h // 2, maxv
    return None, None, maxv


def parse_key_combo(text):
    alias = {"ctrl": "ctrl_l", "control": "ctrl_l", "alt": "alt_l", "shift": "shift_l",
             "win": "cmd", "del": "delete", "pgup": "page_up", "pgdn": "page_down"}
    keys = []
    for part in text.lower().replace(" ", "").split("+"):
        if not part:
            continue
        name = alias.get(part, part)
        if hasattr(keyboard.Key, name):
            keys.append(getattr(keyboard.Key, name))
        elif len(part) == 1:
            keys.append(keyboard.KeyCode.from_char(part))
        else:
            raise ValueError(f"알 수 없는 키: {part}")
    return keys


def smart_needs_rec(step):
    """규칙(항상 규칙)이 있으면 녹화 없어도 됨"""
    return step["type"] == "smart" and not step.get("items") and \
        not (step.get("always") or {}).get("rules") and not (step.get("assist") or {}).get("rules")


def _row_index(iid):
    """목록 줄 이름 → 단계 번호 (퀘스트 순서 줄 's3_2'는 그 단계 3)"""
    iid = str(iid)
    if iid.startswith("s"):
        return int(iid[1:].split("_")[0])
    return int(iid)


def step_sub_lines(step):
    """스마트 단계 밑에 보여줄 순서 목록: [(보여줄 글, 진행도 이름)]"""
    out = []
    if step.get("type") != "smart":
        return out
    stages = [sg for sg in (step.get("stages") or []) if sg.get("markers")]
    for n, sg in enumerate(stages, 1):
        out.append((f"{n}. {sg['name']}", sg["name"]))
    if step.get("stage_default"):
        out.append((f"·  {step['stage_default']['name']} (안내 따라가기)", step["stage_default"]["name"]))
    for n, t in enumerate(step.get("show_list") or [], 1):
        out.append((f"{n}. {t}", t))
    return out


def describe(step):
    t = step["type"]
    memo = step.get("memo", "")
    if t in IMAGE_STEPS:
        mark = "" if img_exists((step.get("image", ""))) else "⚠ 이미지 없음 · "
        pin = ""
        if step.get("pos") and step.get("radius", 120) > 0:
            pin = f"📍({step['pos'][0]},{step['pos'][1]}) ±{step.get('radius', 120)} "
        return f"{mark}{pin}{memo or step.get('image', '')}  ({step.get('timeout', 20)}초)"
    if smart_needs_rec(step):
        return f"⚠ 녹화 필요 — 이 단계를 선택하고 F7 · {memo}"
    if t == "smart" and not step.get("items"):
        n = len((step.get("always") or {}).get("rules", []))
        return f"규칙 {n}개로 진행 (녹화 필요 없음) · {memo}"
    if t == "smart":
        its = step.get("items", [])
        nc = sum(1 for it in its if it["type"] in IMAGE_STEPS)
        miss = sum(1 for it in its if it["type"] in IMAGE_STEPS and not img_exists(it.get("image", "")))
        amiss = sum(len(rule_missing(r)) for rs in smart_rule_sets(step) for r in rs)
        mark = (f"⚠ 이미지 {miss}개 없음 · " if miss else "") + (f"⚠ 규칙 {amiss}개 지정 필요 · " if amiss else "")
        return f"{mark}{memo} — 동작 {len(its)}개 (그림 클릭 {nc}) · 앞 {step.get('window', 6)}개까지 보며 따라감"
    if t == "watch":
        rules = step.get("rules", [])
        miss = sum(len(rule_missing(r)) for r in rules) + (
            1 if step.get("end_image") and not img_exists(step["end_image"]) else 0)
        mark = f"⚠ 지정 안 된 것 {miss}개 · " if miss else ""
        end = "끝 표시 있음" if step.get("end_image") else f"최대 {step.get('max_minutes', 30)}분"
        return f"{mark}{memo} — 규칙 {len(rules)}개 · {end} · {step.get('idle_seconds', 90)}초 멈추면 중단"
    if t == "check_error":
        miss = [d.split(" (")[0] for k, d, req in ERROR_SLOTS
                if req and not img_exists((step.get(k, "")))]
        mark = f"⚠ 이미지 없음: {', '.join(miss)} · " if miss else ""
        return f"{mark}{memo}  (실패 시 '{step.get('goto_image', '')}' 단계로, 최대 {step.get('max_retries', 10)}회)"
    detail = {"type_text": step.get("text", ""), "key": step.get("key", ""),
              "clear": f"Ctrl+A·Del + 백스페이스 {step.get('count', 30)}회",
              "click_pos": ("⚠ 좌표 없음 — 마우스 올리고 F4" if pos_missing(step) else
                            f"화면 좌표 ({step.get('x')}, {step.get('y')})")
                           + (" 더블클릭" if step.get("clicks", 1) == 2 else ""),
              "sleep": f"{step.get('seconds', 1)}초"}.get(t, "")
    return " · ".join(x for x in (memo, detail) if x)


# ---------- 배포판: 허가 목록 (깃 저장소의 허가목록.json) ----------
def pc_id():
    """이 PC 고유번호 (윈도우 MachineGuid → 8자리)"""
    raw = ""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                           winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0))
        raw = winreg.QueryValueEx(k, "MachineGuid")[0]
    except Exception:
        import uuid
        raw = str(uuid.getnode())
    import hashlib
    h = hashlib.sha256(("linM:" + raw).encode()).hexdigest().upper()
    return h[:4] + "-" + h[4:8]


def perm_info():
    """(허가 여부, 이유, {이름, 계정수, ...})"""
    try:
        with open(os.path.join(BASE_DIR, "허가목록.json"), encoding="utf-8-sig") as f:
            d = json.load(f)
    except Exception as e:
        return False, f"허가목록.json 을 못 읽음 ({e}) → 업데이트.bat 실행", {}
    if d.get("전체정지"):
        return False, str(d.get("전체정지_메시지") or "관리자가 전체 사용을 멈췄습니다"), {}
    me = pc_id()
    ent = (d.get("PC") or {}).get(me)
    if not ent:
        return False, f"등록되지 않은 PC입니다. PC번호 [{me}] 를 관리자에게 보내 주세요", {}
    if ent.get("사용") is False:
        return False, "관리자가 이 PC의 사용을 멈췄습니다", ent
    end = str(ent.get("기간") or "").strip()
    if end and time.strftime("%Y-%m-%d") > end:
        return False, f"사용 기간이 끝났습니다 ({end})", ent
    ent = dict(ent)
    ent.setdefault("계정수", d.get("기본계정수", 50))
    return True, "", ent


class ImageMacroApp:
    def __init__(self, root):
        self.root = root
        self.steps = []
        self.running = False
        self.stop_flag = threading.Event()
        self.ui_q = queue.Queue()
        self.kb = keyboard.Controller()
        self.ms = mouse.Controller()
        self.last_acc = None   # 마지막으로 쓴 계정 (이어서 실행용)
        # 따라하기 녹화
        self.collecting = False      # 📸 장면 모으기 모드 (F6 = 화면 저장)
        self.scene_region = self._load_region()   # (left, top, width, height) — 게임 화면 영역
        self.teaching = False
        self.teach_q = queue.Queue()
        self.teach_insert = 0
        self.teach_added = 0
        self.win_rect = (0, 0, 0, 0)
        self._tl = threading.local()

        self._build_ui()
        self.listener = keyboard.Listener(on_press=self._on_key)
        self.listener.daemon = True
        self.listener.start()
        self.m_listener = mouse.Listener(on_click=self._on_teach_click)
        self.m_listener.daemon = True
        self.m_listener.start()
        threading.Thread(target=self._teach_worker, daemon=True).start()
        self.root.after(50, self._poll_ui)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ================= 화면 =================
    def _build_ui(self):
        r = self.root
        r.title(f"매클 ver.{APP_VERSION} (튜토리얼 규칙 확인 중...)")
        r.attributes("-topmost", False)      # 게임 화면을 가리지 않게 (항상 위 X)
        pad = {"padx": 5, "pady": 3}

        self.status = tk.StringVar(value="대기 중 — [기본 시나리오 만들기]부터 시작하세요")
        self.status_lbl = tk.Label(r, textvariable=self.status, font=("맑은 고딕", 11, "bold"),
                                   bg="#dfe6e9", pady=6)
        self.status_lbl.grid(row=0, column=0, columnspan=2, sticky="ew", **pad)

        lf = ttk.Frame(r)
        lf.grid(row=1, column=0, sticky="nsew", **pad)
        self._list_frame = lf
        self.tree = ttk.Treeview(lf, columns=("no", "type", "desc"), show="headings", height=18)
        for col, txt, w in (("no", "#", 35), ("type", "종류", 95), ("desc", "내용", 360)):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor="center" if col == "no" else "w")
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.configure(selectmode="extended")   # Ctrl/Shift+클릭으로 여러 개 선택
        self.tree.bind("<Double-1>", lambda e: self.edit_step())
        self.tree.bind("<Prior>", lambda e: (self.move_step(-1), "break")[1])    # Page Up
        self.tree.bind("<Next>", lambda e: (self.move_step(1), "break")[1])      # Page Down
        self.tree.bind("<Delete>", lambda e: (self.delete_step(), "break")[1])
        self.tree.tag_configure("current", background="#ffeaa7")
        self.tree.tag_configure("group", background="#dfe6e9", font=("맑은 고딕", 9, "bold"))
        self.tree.tag_configure("sub", foreground="#2d3436")
        self.tree.tag_configure("stage_now", background="#55efc4", font=("맑은 고딕", 9, "bold"))
        self.tree.tag_configure("missing", foreground="#d63031")

        bf = ttk.Frame(r)
        bf.grid(row=1, column=1, sticky="n", **pad)
        self.edit_frames = [bf]
        buttons = [
            ("📐 게임 화면 영역 지정", self.select_scene_region),
            ("📸 장면 모으기 (켜면 F6=화면 저장)", self.toggle_collect),
            ("📂 장면캡처 폴더 열기", self.open_scene_dir),
            ("★ 기본 시나리오 만들기", self.make_default),
            ("🔁 가입/로그인창 → 좌표 방식", self.convert_protected),
            ("🎥 따라하기 녹화 (F7)", self.toggle_teach),
            ("🧠 선택 단계 → 스마트 재생", self.wrap_selected_smart),
            ("📷 선택 단계 이미지 지정 (F6=즉시)", self.recapture_selected),
            None,
            ("📷 + 이미지 클릭", lambda: self.capture_new("click")),
            ("📷 + 있으면 클릭(팝업)", lambda: self.capture_new("click_if")),
            ("📷 + 나올때까지 대기", lambda: self.capture_new("wait_img")),
            ("+ 아이디 입력", lambda: self.add_step({"type": "type_id"})),
            ("+ 비밀번호 입력", lambda: self.add_step({"type": "type_pw"})),
            ("+ 캐릭터명 입력", lambda: self.add_step({"type": "type_name"})),
            ("+ 규칙 반복 (퀘스트)", self.add_watch),
            ("+ 좌표 클릭 (F4 핫키 꺼짐)", lambda: messagebox.showinfo(
                "좌표 클릭", "F4 핫키는 꺼져 있습니다. 좌표는 단계를 더블클릭해서 X·Y를 직접 고치세요.\n\n"
                             "· 좌표 클릭 단계를 선택한 상태면 → 그 단계의 위치가 바뀜\n"
                             "· 다른 단계를 선택한 상태면 → 그 아래에 새 단계 추가\n\n"
                             "캡처가 막힌 창(회원가입/로그인 등)에 쓰세요.")),
            ("+ 칸 비우기", lambda: self.add_step(dict(CLEAR))),
            ("+ 글자 입력", self.add_text_step),
            ("+ 키 누르기", self.add_key_step),
            ("+ 대기(초)", self.add_sleep_step),
            None,
            ("▲ 위로 (PgUp)", lambda: self.move_step(-1)),
            ("▼ 아래로 (PgDn)", lambda: self.move_step(1)),
            ("수정 (더블클릭)", self.edit_step),
            ("삭제 (Del)", self.delete_step),
            ("🔍 찾기 테스트", self.test_find),
        ]
        for b in buttons:
            if b is None:
                ttk.Separator(bf).pack(fill="x", pady=4)
            else:
                ttk.Button(bf, text=b[0], command=b[1]).pack(fill="x", pady=1)

        of = ttk.LabelFrame(r, text=" 실행 설정 ")
        of.grid(row=2, column=0, columnspan=2, sticky="ew", **pad)
        self.edit_frames.append(of)
        self.repeat = tk.IntVar(value=1)
        self.step_gap = tk.DoubleVar(value=0.4)
        self.loop_gap = tk.DoubleVar(value=2.0)
        self.id_prefix = tk.StringVar(value="")
        self.id_len = tk.IntVar(value=8)
        self.pw_len = tk.IntVar(value=8)
        self.name_len = tk.IntVar(value=8)
        self.type_mode = tk.StringVar(value="일반")
        self.cap_delay = tk.IntVar(value=0)
        self.keep_going = tk.BooleanVar(value=True)
        rows = [
            ("반복 횟수 (0=무한)", ttk.Spinbox(of, from_=0, to=99999, textvariable=self.repeat, width=7)),
            ("단계 사이 간격(초)", ttk.Spinbox(of, from_=0, to=10, increment=0.1, textvariable=self.step_gap, width=7)),
            ("반복 사이 대기(초)", ttk.Spinbox(of, from_=0, to=600, increment=0.5, textvariable=self.loop_gap, width=7)),
            ("아이디 앞글자(선택)", ttk.Entry(of, textvariable=self.id_prefix, width=9)),
            ("아이디 길이 3~8", ttk.Spinbox(of, from_=3, to=8, textvariable=self.id_len, width=7)),
            ("비밀번호 길이 8~32", ttk.Spinbox(of, from_=8, to=32, textvariable=self.pw_len, width=7)),
            ("캐릭터명 길이 2~8", ttk.Spinbox(of, from_=2, to=8, textvariable=self.name_len, width=7)),
            ("글자 입력 방식", ttk.Combobox(of, textvariable=self.type_mode, values=["일반", "게임용(키코드)"],
                                        state="readonly", width=13)),
            ("캡처 전 대기(초)", ttk.Spinbox(of, from_=0, to=10, textvariable=self.cap_delay, width=7)),
        ]
        for i, (label, w) in enumerate(rows):
            c = (i // 3) * 2
            ttk.Label(of, text=label).grid(row=i % 3, column=c, sticky="w", padx=4, pady=2)
            w.grid(row=i % 3, column=c + 1, sticky="w", padx=4, pady=2)
        ttk.Checkbutton(of, text="단계가 실패해도 멈추지 말고 다음 단계로", variable=self.keep_going).grid(
            row=4, column=0, columnspan=6, sticky="w", padx=4)
        self.current_acc = tk.StringVar(value="계정은 실행할 때 만들어지고 accounts.csv에 저장됩니다")
        ttk.Label(of, textvariable=self.current_acc, foreground="#0984e3").grid(
            row=3, column=0, columnspan=6, sticky="w", padx=4)

        sf = ttk.Frame(r)
        sf.grid(row=5, column=0, columnspan=2, sticky="ew", **pad)
        ttk.Label(sf, text="시나리오:", font=("맑은 고딕", 10, "bold")).pack(side="left", padx=2)
        self.scen_var = tk.StringVar(value=SCENARIOS[-1][0])
        cb = ttk.Combobox(sf, textvariable=self.scen_var, values=[n for n, _ in SCENARIOS], state="readonly", width=26)
        cb.pack(side="left", padx=2)
        cb.bind("<<ComboboxSelected>>", lambda e: self.switch_scenario())
        # 데스크탑용(큰 모니터: 새 창은 항상 위쪽 가운데) / 노트북용(작은 화면: 다른 리니지M 창과 안 겹치는 자리)
        _pm = "데스크탑용"
        try:
            _v = open(os.path.join(BASE_DIR, "PC종류.txt"), encoding="utf-8").read().strip()
            if _v in ("데스크탑용", "노트북용"):
                _pm = _v
        except Exception:
            pass
        self.pc_mode = tk.StringVar(value=_pm)
        self._pc_mode = _pm
        if DIST:
            # 배포판: 게임 글자가 크게 나오는 PC(노트북형)면 노트북용 그림을 씀 (화면크기.txt, 실행할 때 자동으로 잼)
            _pm = "노트북용" if ui_size_saved() == "큼" else "데스크탑용"
            self.pc_mode.set(_pm)
            self._pc_mode = _pm
        pcb = ttk.Combobox(sf, textvariable=self.pc_mode, values=["데스크탑용", "노트북용"], state="readonly", width=9)
        if not DIST:
            pcb.pack(side="left", padx=2)

        def _pc_changed(_e=None):
            self._pc_mode = self.pc_mode.get()
            try:
                with open(os.path.join(BASE_DIR, "PC종류.txt"), "w", encoding="utf-8") as f:
                    f.write(self._pc_mode)
            except Exception:
                pass
            try:
                self.set_status(f"{self._pc_mode}로 바꿈 (새 게임 창 놓는 자리)", "#74b9ff")
            except Exception:
                pass
        pcb.bind("<<ComboboxSelected>>", _pc_changed)
        ttk.Button(sf, text="▶ 실행 (F10)", command=self.start).pack(side="left", padx=2)
        if not DIST:
            ttk.Button(sf, text="⏩ 선택 단계부터 (F9)", command=self.start_from_selected).pack(side="left", padx=2)
        ttk.Button(sf, text="■ 정지 (F8)", command=self.stop).pack(side="left", padx=2)
        sf2 = ttk.Frame(r)
        sf2.grid(row=6, column=0, columnspan=2, sticky="ew", padx=5, pady=1)
        ttk.Label(sf2, textvariable=self.current_acc, foreground="#0984e3", font=("맑은 고딕", 8)).pack(side="left")
        # 시나리오2: 순번 이어하기 (끊으면 다음 번호부터) / 원하는 번호부터 시작
        self.last_no_var = tk.StringVar(value="")
        ttk.Label(sf2, textvariable=self.last_no_var, foreground="#6c5ce7", font=("맑은 고딕", 9, "bold")).pack(side="right", padx=4)
        _ln = last_no_load()[0]
        self.start_no_var = tk.StringVar(value=str(_ln + 1 if _ln else 1))
        ttk.Button(sf2, text="💾 저장", width=6, command=self._save_start_no).pack(side="right", padx=(2, 0))
        _sp = ttk.Spinbox(sf2, from_=1, to=99999, width=6, textvariable=self.start_no_var)
        _sp.pack(side="right")
        _sp.bind("<Return>", lambda e: self._save_start_no())
        ttk.Label(sf2, text="시작 순번", font=("맑은 고딕", 9)).pack(side="right", padx=(8, 2))
        self.root.after(200, self._refresh_last_no)
        sf3 = ttk.Frame(r)
        sf3.grid(row=7, column=0, columnspan=2, sticky="ew", padx=5, pady=2)
        if DIST:
            # 배포판: 아래 버튼은 7개만, 2줄로 (계정현황·실행기록·막힘기록·통장 계정 / 화면세팅·처음 설정·크기 고정)
            sf4 = ttk.Frame(r)
            sf4.grid(row=8, column=0, columnspan=2, sticky="ew", padx=5, pady=(0, 2))
            ttk.Button(sf3, text="계정현황", command=self.show_acc_status).pack(side="left", padx=2)
            ttk.Button(sf3, text="실행기록", command=lambda: self._open_file("실행기록.txt")).pack(side="left", padx=2)
            ttk.Button(sf3, text="막힘기록", command=lambda: self._open_file("막힘기록")).pack(side="left", padx=2)
            ttk.Button(sf3, text="🏦 통장 계정", command=self._ask_recv_account).pack(side="left", padx=2)
            self.cap_btn = ttk.Button(sf3, text="📸 클릭캡처 꺼짐", command=self.toggle_click_capture)
            self.cap_btn.pack(side="left", padx=2)
            ttk.Button(sf3, text="📂", width=3, command=self._open_cap_dir).pack(side="left", padx=1)
            ttk.Button(sf4, text="🖥 화면세팅", command=self.layout_setup).pack(side="left", padx=2)
            ttk.Button(sf4, text="⚙ 처음 설정", command=self._dist_setup).pack(side="left", padx=2)
            self.size_btn = ttk.Button(sf4, text=("📐 크기 고정됨" if os.path.exists(os.path.join(BASE_DIR, "창크기2.txt"))
                                                 else "📐 크기 고정"), command=self._toggle_size_lock)
            self.size_btn.pack(side="left", padx=2)
            self.spot_var = tk.BooleanVar(value=newwin_spot() == "통장옆")

            def _spot_toggle():
                try:
                    with open(os.path.join(BASE_DIR, "새창자리.txt"), "w", encoding="utf-8") as f:
                        f.write("통장옆" if self.spot_var.get() else "왼쪽아래")
                except Exception:
                    pass
                self.set_status("🪟 새 게임 창 자리: " + ("위쪽 · 통장 창 오른쪽 옆" if self.spot_var.get()
                                                     else "왼쪽 아래"), "#74b9ff")
            ttk.Checkbutton(sf4, text="새창 통장옆", variable=self.spot_var, command=_spot_toggle).pack(side="left", padx=2)
            self.test_var = tk.BooleanVar(value=test_mode())

            def _test_toggle():
                tp = os.path.join(BASE_DIR, "테스트.txt")
                try:
                    if self.test_var.get():
                        open(tp, "w", encoding="utf-8").write("테스트 모드\n")
                    elif os.path.exists(tp):
                        os.remove(tp)
                except Exception:
                    pass
                self.set_status("🧪 테스트 모드: 기록 안 함 · 이미 한 계정도 다시 · 다이아 0이어도 거래까지 · 05시 안 기다림"
                                if self.test_var.get() else "테스트 모드 꺼짐 (평소대로 기록·하루 한 번)", "#ffeaa7")
            ttk.Checkbutton(sf4, text="🧪테스트", variable=self.test_var, command=_test_toggle).pack(side="left", padx=2)
            _hid = ttk.Frame(r)          # 나머지 버튼은 안 보이는 곳에 (기능은 그대로)
            sf3 = _hid
        else:
            ttk.Button(sf3, text="계정현황", command=self.show_acc_status).pack(side="left", padx=2)
        if not DIST:
            ttk.Button(sf3, text="시나리오2 기록", command=lambda: self._open_file("시나리오2_기록.csv")).pack(side="left", padx=2)
            ttk.Button(sf3, text="실행기록", command=lambda: self._open_file("실행기록.txt")).pack(side="left", padx=2)
            ttk.Button(sf3, text="막힘기록", command=lambda: self._open_file("막힘기록")).pack(side="left", padx=2)
        # 자동캡처 = 매크로가 누를 때마다 화면 저장 (문제 찾기용 · 판단에는 안 씀) → 기본 꺼짐
        try:
            self._auto_cap = open(os.path.join(BASE_DIR, "자동캡처설정.txt"), encoding="utf-8").read().strip() == "켜짐"
        except Exception:
            self._auto_cap = False
        self.autocap_btn = ttk.Button(sf3, command=self.toggle_auto_capture,
                                      text="🖼 자동캡처 켜짐" if self._auto_cap else "🖼 자동캡처 꺼짐")
        self.autocap_btn.pack(side="left", padx=2)
        if not DIST:
            self.cap_btn = ttk.Button(sf3, text="📸 클릭캡처 꺼짐", command=self.toggle_click_capture)
            self.cap_btn.pack(side="left", padx=2)
        ttk.Button(sf3, text="📂 캡처폴더", command=self.open_capture_dir).pack(side="left", padx=2)
        ttk.Button(sf3, text="🖥 화면세팅", command=self.layout_setup).pack(side="left", padx=2)
        ttk.Button(sf3, text="🏦 통장 계정", command=self._ask_recv_account).pack(side="left", padx=2)
        ttk.Button(sf3, text="🧪 복구 시험", command=self._recover_test).pack(side="left", padx=2)
        self.tele_var = tk.BooleanVar(value=self._tele_on())

        def _tele_toggle():
            try:
                with open(os.path.join(BASE_DIR, "지저성이동.txt"), "w", encoding="utf-8") as f:
                    f.write("켬" if self.tele_var.get() else "끔")
            except Exception:
                pass
            self.set_status("🗺 지저성 마을로 지도 이동 " + ("켬" if self.tele_var.get() else "끔"), "#74b9ff")
        ttk.Checkbutton(sf3, text="🗺지저성", variable=self.tele_var, command=_tele_toggle).pack(side="left", padx=2)
        if not DIST:
            self.size_btn = ttk.Button(sf3, text=("📐 크기 고정됨" if os.path.exists(os.path.join(BASE_DIR, "창크기2.txt"))
                                                 else "📐 크기 고정"), command=self._toggle_size_lock)
            self.size_btn.pack(side="left", padx=2)
        try:
            self._chain_on = open(os.path.join(BASE_DIR, "자동연결.txt"), encoding="utf-8").read().strip() != "꺼짐"
        except Exception:
            self._chain_on = True
        if DIST:
            self._chain_on = False
        self.chain_var = tk.BooleanVar(value=self._chain_on)
        if not DIST:
            ttk.Checkbutton(sf3, text="🔁2→1", variable=self.chain_var, command=self.toggle_chain).pack(side="left", padx=2)
        self.edit_mode = tk.BooleanVar(value=False)
        ttk.Checkbutton(sf3, text="편집", variable=self.edit_mode, command=self._apply_edit_mode).pack(side="right", padx=4)
        self.root.after(100, self._apply_edit_mode)
        self.root.after(300, self._restore_pos)

        cf = ttk.Frame(r)
        cf.grid(row=3, column=0, columnspan=2, sticky="ew", **pad)
        ttk.Button(cf, text="▶ 처음부터 실행 (F10)", command=self.start).pack(side="left", expand=True, fill="x", padx=2)
        ttk.Button(cf, text="⏩ 선택 단계부터 (F9)", command=self.start_from_selected).pack(
            side="left", expand=True, fill="x", padx=2)
        ttk.Button(cf, text="■ 정지 (F8)", command=self.stop).pack(side="left", expand=True, fill="x", padx=2)
        ttk.Button(cf, text="저장", command=self.save).pack(side="left", padx=2)
        ttk.Button(cf, text="불러오기", command=self.load).pack(side="left", padx=2)
        ttk.Button(cf, text="계정목록 열기", command=self.open_accounts).pack(side="left", padx=2)

        warn = ttk.Label(r, text="비상정지: F8 또는 마우스를 화면 왼쪽 위 끝으로 · 이 창은 버튼을 가리지 않게 구석에 두세요",
                         foreground="#c0392b")
        warn.grid(row=4, column=0, columnspan=2, **pad)
        self.edit_frames += [cf, warn]      # 단계 목록(lf)은 항상 보임 — 지금 어느 단계(출석·튜토리얼…)인지 확인용

    def _open_cap_dir(self):
        d = os.path.join(BASE_DIR, CAP_DIR_NAME)
        os.makedirs(d, exist_ok=True)
        try:
            os.startfile(d)
        except Exception as e:
            self.set_status(f"폴더 열기 실패: {d} ({e})", "#ff7675")

    def toggle_click_capture(self):
        """직접 게임을 하면서 클릭할 때마다 그 순간 화면을 '장면캡처_수동' 폴더에 저장"""
        from pynput import mouse as _mouse
        if getattr(self, "_cap_listener", None):
            self._cap_listener.stop()
            self._cap_listener = None
            self.cap_btn.configure(text="📸 클릭캡처 꺼짐")
            self.set_status(f"클릭캡처 끝 — {getattr(self, '_cap_n', 0)}장 저장 ({CAP_DIR_NAME} 폴더 · 📂 버튼)", "#55efc4")
            return
        if self.running:
            messagebox.showinfo("알림", "매크로 실행 중에는 켤 수 없습니다. F8로 멈춘 뒤 켜세요.")
            return
        d = os.path.join(BASE_DIR, CAP_DIR_NAME)
        os.makedirs(d, exist_ok=True)
        self._cap_n = len([f for f in os.listdir(d) if f.endswith(".png")])

        def save(x, y, raw, m0):
            try:
                img = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
                rc = self._new_client_rect()
                if not DIST and rc and rc[0] <= x <= rc[2] and rc[1] <= y <= rc[3]:
                    L, T, R, B = rc                          # 게임 창 안을 클릭 → 게임 창만 (배포판은 모니터 전체)
                else:
                    with mss.mss() as sc:                   # 그 밖 → 클릭한 모니터 전체 (접속기·가입창 등)
                        mon = next((m for m in sc.monitors[1:] if m["left"] <= x < m["left"] + m["width"]
                                    and m["top"] <= y < m["top"] + m["height"]), sc.monitors[1])
                    L, T, R, B = mon["left"], mon["top"], mon["left"] + mon["width"], mon["top"] + mon["height"]
                crop = img[max(0, T - m0["top"]):B - m0["top"], max(0, L - m0["left"]):R - m0["left"]]
                self._cap_n += 1
                name = f"{self._cap_n:04d}_{time.strftime('%H%M%S')}_x{x - L}_y{y - T}.png"
                ok, buf = cv2.imencode(".png", crop)
                if ok:
                    buf.tofile(os.path.join(d, name))
                self.ui(lambda n=self._cap_n: self.set_status(f"📸 클릭캡처 중 — {n}장 저장  (버튼 다시 누르면 끝)", "#74b9ff"))
            except Exception as e:
                self.ui(lambda e=e: self.set_status(f"클릭캡처 저장 실패: {e}", "#ff7675"))

        def on_click(x, y, button, pressed):
            if not pressed or button != _mouse.Button.left:
                return
            try:                                             # 매크로 창 자체를 누른 건 저장 안 함
                rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
                if rx <= x <= rx + self.root.winfo_width() and ry - 40 <= y <= ry + self.root.winfo_height():
                    return
            except Exception:
                pass
            try:
                with mss.mss() as sc:                       # 누르는 순간 화면 (클릭 결과가 반영되기 전)
                    m0 = dict(sc.monitors[0])
                    raw = np.array(sc.grab(m0))
            except Exception:
                return
            threading.Thread(target=save, args=(int(x), int(y), raw, m0), daemon=True).start()
        self._cap_listener = _mouse.Listener(on_click=on_click)
        self._cap_listener.start()
        self.cap_btn.configure(text="📸 클릭캡처 켜짐 (끄기)")
        self.set_status("📸 클릭캡처 켜짐 — 직접 게임을 진행하세요. 왼쪽 클릭마다 화면 저장", "#74b9ff")

    def _locked_size(self):
        try:
            w, h = [int(v) for v in open(os.path.join(BASE_DIR, "창크기2.txt"), encoding="utf-8").read().split("x")[:2]]
            return (w, h) if w >= 200 and h >= 150 else None
        except Exception:
            return None

    def _toggle_size_lock(self):
        """매크로 창 크기 고정: 손으로 원하는 크기로 줄인 뒤 누르면 그 크기를 기억 (다시 누르면 풀림)"""
        fp = os.path.join(BASE_DIR, "창크기2.txt")
        if os.path.exists(fp):
            try:
                os.remove(fp)
            except Exception:
                pass
            self.size_btn.configure(text="📐 크기 고정")
            self._geom_t = time.time()
            self.root.geometry("")
            self.set_status("📐 매크로 창 크기 고정 풀림 (내용에 맞게)", "#74b9ff")
            return
        self.root.update_idletasks()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        try:
            with open(fp, "w", encoding="utf-8") as f:
                f.write(f"{w}x{h}")
        except Exception:
            pass
        self.size_btn.configure(text="📐 크기 고정됨")
        self.set_status(f"📐 매크로 창 크기 {w}x{h}로 고정 (다음에 켜도 이 크기)", "#74b9ff")

    def _restore_pos(self):
        """창 위치 기억: 처음엔 화면 왼쪽 아래, 옮기면 그 자리를 다음에도 씀"""
        fp = os.path.join(BASE_DIR, "창위치.txt")
        try:
            x, y = [int(v) for v in open(fp, encoding="utf-8").read().split(",")[:2]]
        except Exception:
            x, y = 0, max(0, self.root.winfo_screenheight() - 600)
        _ls = self._locked_size()
        self._geom_t = time.time()
        self.root.geometry(f"{_ls[0]}x{_ls[1]}+{x}+{y}" if _ls else f"+{x}+{y}")
        self._last_pos = (x, y)

        def keep():
            try:
                pos = (self.root.winfo_x(), self.root.winfo_y())
                if pos != getattr(self, "_last_pos", None):
                    self._last_pos = pos
                    with open(fp, "w", encoding="utf-8") as f:
                        f.write(f"{pos[0]},{pos[1]}")
                # 창 크기도 기억: 마우스로 창 테두리를 끌어 줄이거나 늘리면 그 크기를 저장 → 다음에도 그 크기
                sz = (self.root.winfo_width(), self.root.winfo_height())
                if getattr(self, "_last_size", None) is None or time.time() - getattr(self, "_geom_t", 0) < 3:
                    self._last_size = sz           # 켤 때·매크로가 스스로 크기를 바꾼 직후는 저장 안 함
                elif sz != self._last_size and sz[0] >= 200 and sz[1] >= 150:
                    self._last_size = sz
                    with open(os.path.join(BASE_DIR, "창크기2.txt"), "w", encoding="utf-8") as f:
                        f.write(f"{sz[0]}x{sz[1]}")
                    if hasattr(self, "size_btn"):
                        self.size_btn.configure(text="📐 크기 고정됨")
            except Exception:
                pass
            self.root.after(2000, keep)
        self.root.after(3000, keep)

    def _apply_edit_mode(self):
        for fr in self.edit_frames:
            if self.edit_mode.get():
                fr.grid()
            else:
                fr.grid_remove()
        self.status_lbl.configure(font=("맑은 고딕", 11 if self.edit_mode.get() else 9, "bold"),
                                  pady=6 if self.edit_mode.get() else 2, wraplength=0 if self.edit_mode.get() else 460)
        _ls = self._locked_size() if hasattr(self, "_locked_size") else None
        self._geom_t = time.time()
        self.root.geometry(f"{_ls[0]}x{_ls[1]}" if _ls else "")       # 고정 크기 or 내용에 맞게

    def switch_scenario(self):
        if self.running:
            messagebox.showinfo("알림", "실행 중에는 바꿀 수 없습니다. F8로 먼저 멈추세요.")
            return
        fn = dict(SCENARIOS)[self.scen_var.get()]
        path = os.path.join(BASE_DIR, fn)
        if not os.path.exists(path):
            messagebox.showwarning("없음", f"{fn} 파일이 폴더에 없습니다.")
            return
        self.load(path)

    def _run_chain(self, which):
        """시나리오2 ↔ 시나리오1 자동 넘어가기"""
        name = SCENARIOS[0][0] if which == "s1" else SCENARIOS[-1][0]
        self.scen_var.set(name)
        self.switch_scenario()
        self._chain_mode = which
        self.set_status("🔁 " + ("시나리오2 끝 → 시나리오1(새 계정 만들기) 시작" if which == "s1"
                               else "05시 지남 → 시나리오2(기존 계정 다이아) 시작"), "#74b9ff")
        self._chain_starting = True

        def _go():
            self.start()
            if not self.running:
                # 시작 못 함 (그림 없음 등 알림창) → 기록에 남김
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + "⛔ 자동 넘어가기: " + name + " 시작 못 함 (매크로 창에 뜬 알림 확인)\n")
                except Exception:
                    pass
        self.root.after(3000, _go)

    def toggle_chain(self):
        self._chain_on = bool(self.chain_var.get())
        try:
            with open(os.path.join(BASE_DIR, "자동연결.txt"), "w", encoding="utf-8") as f:
                f.write("켜짐" if self._chain_on else "꺼짐")
        except Exception:
            pass

    def toggle_auto_capture(self):
        self._auto_cap = not getattr(self, "_auto_cap", False)
        self.autocap_btn.configure(text="🖼 자동캡처 켜짐" if self._auto_cap else "🖼 자동캡처 꺼짐")
        try:
            with open(os.path.join(BASE_DIR, "자동캡처설정.txt"), "w", encoding="utf-8") as f:
                f.write("켜짐" if self._auto_cap else "꺼짐")
        except Exception:
            pass
        self.set_status("🖼 자동캡처 켜짐 — 매크로가 누를 때마다 화면 저장 (장면캡처_자동 폴더)" if self._auto_cap
                        else "🖼 자동캡처 꺼짐 — 매크로 클릭 화면을 저장하지 않음", "#74b9ff")

    def open_capture_dir(self):
        """클릭캡처(손으로 누른 화면) 폴더 → 없으면 자동캡처 폴더 → 없으면 매크로 폴더"""
        for name in (CAP_DIR_NAME, "장면캡처_자동"):
            path = os.path.join(BASE_DIR, name)
            if os.path.isdir(path):
                if sys.platform == "win32":
                    os.startfile(path)
                return
        if sys.platform == "win32":
            os.startfile(BASE_DIR)

    def _open_file(self, name):
        path = os.path.join(BASE_DIR, name)
        if not os.path.exists(path):
            messagebox.showinfo("알림", f"아직 {name} 파일이 없습니다.")
        elif sys.platform == "win32":
            os.startfile(path)

    def ui(self, fn):
        self.ui_q.put(fn)

    def _poll_ui(self):
        try:
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        try:
            self.win_rect = (self.root.winfo_rootx(), self.root.winfo_rooty(),
                             self.root.winfo_width(), self.root.winfo_height())
        except tk.TclError:
            pass
        self.root.after(50, self._poll_ui)

    def set_status(self, text, color="#dfe6e9"):
        self.status.set(text)
        self.status_lbl.config(bg=color)

    def refresh_list(self, current=None, keep_sel=True):
        sel = self.selected_index() if keep_sel else None
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self.steps):
            tags = []
            if i == current:
                tags.append("current")
            if any(req and not img_exists((f)) for _, f, req in step_images(s)) or pos_missing(s) \
                    or (s["type"] == "watch" and any(rule_missing(r) for r in s.get("rules", []))) \
                    or (s["type"] == "smart" and (smart_needs_rec(s) or
                                                  any(rule_missing(r) for rs in smart_rule_sets(s) for r in rs))):
                tags.append("missing")
            grp = s.get("group") if s["type"] == "smart" else None
            if grp:
                tags.append("group")
            self.tree.insert("", "end", iid=str(i),
                             values=(i + 1, ("■ " + grp) if grp else STEP_NAMES[s["type"]], describe(s)),
                             tags=tags)
            # 스마트 단계 아래에 퀘스트 순서(진행도)를 한 줄씩 보여줌
            for k, line in enumerate(step_sub_lines(s)):
                st_tags = ["sub"]
                mark = getattr(self, "_stage_mark", None)
                if mark and mark[0] == i and mark[1] == line[1]:
                    st_tags.append("stage_now")
                self.tree.insert("", "end", iid=f"s{i}_{k}", values=("", "", f"      {line[0]}"), tags=st_tags)
        if current is not None and current < len(self.steps):
            self.tree.see(str(current))
        elif sel is not None and sel < len(self.steps):
            self.tree.selection_set(str(sel))

    def selected_index(self):
        sel = self.tree.selection()
        return _row_index(sel[0]) if sel else None

    def selected_indices(self):
        return sorted({_row_index(i) for i in self.tree.selection()})

    def _select(self, idxs):
        ids = [str(i) for i in idxs if 0 <= i < len(self.steps)]
        if ids:
            self.tree.selection_set(ids)
            self.tree.focus(ids[0])
            self.tree.see(ids[0])

    # ================= 단계 편집 =================
    def make_default(self):
        if self.running:
            return
        if self.steps and not messagebox.askyesno("확인", "지금 단계를 지우고 기본 시나리오로 바꿀까요?"):
            return
        self.steps = [dict(s) for s in DEFAULT_SCENARIO]
        self.refresh_list(keep_sel=False)
        self.set_status("빨간 단계를 하나씩 선택 → [📷 선택 단계 이미지 지정]", "#ffeaa7")

    def convert_protected(self):
        """캡처가 막힌 회원가입/로그인 창의 이미지 단계를 좌표 클릭으로 바꿈 (나머지는 그대로)"""
        if self.running:
            return
        new, changed = [], 0
        for st in self.steps:
            if st["type"] in IMAGE_STEPS and st.get("image") in PROTECTED_TO_POS:
                memo = PROTECTED_TO_POS[st["image"]]
                new.append(pos_step(memo))
                changed += 1
                if st["image"] == "04_가입하기버튼.png":
                    new.append({"type": "sleep", "seconds": 2.0, "memo": "가입 처리 기다림"})
                continue
            if st["type"] == "click_if" and st.get("image") == "05_가입완료_확인.png":
                new.append({"type": "key", "key": "enter", "memo": "가입완료 팝업 닫기 (없으면 이 단계 삭제)"})
                changed += 1
                continue
            new.append(st)
            if st["type"] in IMAGE_STEPS and st.get("image") == "01_회원가입버튼.png":
                new.append({"type": "sleep", "seconds": 1.5, "memo": "회원가입 창 뜨는 시간"})
        if not changed:
            messagebox.showinfo("알림", "바꿀 단계가 없습니다. (이미 좌표 방식이거나 이름이 다른 단계)")
            return
        # 같은 대기 단계가 이미 있으면 중복 제거
        cleaned = []
        for st in new:
            if cleaned and st["type"] == "sleep" and cleaned[-1]["type"] == "sleep" \
                    and st.get("memo") == cleaned[-1].get("memo"):
                continue
            cleaned.append(st)
        self.steps = cleaned
        self.refresh_list(keep_sel=False)
        first = next((j for j, st in enumerate(self.steps) if pos_missing(st)), None)
        if first is not None:
            self._select([first])
        self.set_status(f"{changed}개 단계를 바꿈 — 게임에서 회원가입 창을 열고, 각 칸 위에 마우스 올리고 F4",
                        "#ffeaa7")

    # ================= 규칙 반복 편집 =================
    def add_watch(self):
        st = new_watch()
        self.add_step(st)
        self.edit_watch(st)

    def edit_watch(self, s):
        for r in s.get("rules", []):
            norm_rule(r)
        d = tk.Toplevel(self.root)
        d.title("규칙 반복 — 위에서부터 확인해서, 조건이 맞는 첫 규칙을 실행")
        d.attributes("-topmost", True)
        lb = tk.Listbox(d, width=92, height=16, activestyle="none", exportselection=False,
                        font=("맑은 고딕", 9))
        lb.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=8, pady=6)
        info = tk.StringVar()
        ttk.Label(d, textvariable=info, foreground="#2d3436", justify="left", wraplength=640).grid(
            row=2, column=0, sticky="w", padx=8)

        def mark(sp):
            if not sp:
                return "-"
            return "✔" if img_exists(sp.get("image", "")) else "✖"

        def line(i, r):
            parts = [f"보이면:{mark(r['when'])}"]
            if r["target"]:
                parts.append(f"누를것:{mark(r['target'])}")
            if r["unless"]:
                bad = sum(1 for u in r["unless"] if not img_exists(u.get("image", "")))
                parts.append(f"건너뜀:{len(r['unless'])}개" + (f"(✖{bad})" if bad else ""))
            if r["use_click_at"]:
                parts.append("좌표:" + ("✔" if r["click_at"] else "✖"))
            if r.get("hold_key"):
                parts.append(f"키유지:{r['hold_key']}")
            if r["max_tries"] > 0:
                ok = "✔" if (r["fallback_at"] or r["fallback_use_walk"]) else "✖"
                parts.append(f"{r['max_tries']}번 안되면 이동:{ok}")
            if r["finish"]:
                parts.append("→끝")
            warn = "⚠ " if rule_missing(r) else ""
            return f"{i + 1:>2}. {warn}{r['memo']}   [{' · '.join(parts)} · 쿨타임 {r['cooldown']}초]"

        def refresh(sel=None):
            lb.delete(0, "end")
            for i, r in enumerate(s["rules"]):
                lb.insert("end", line(i, r))
                if rule_missing(r):
                    lb.itemconfig(i, fg="#d63031")
            if sel is not None and 0 <= sel < len(s["rules"]):
                lb.selection_set(sel)
                lb.see(sel)
            show_info()
            self.refresh_list()

        def cur():
            sel = lb.curselection()
            return sel[0] if sel else None

        def show_info(*_):
            i = cur()
            if i is None:
                info.set("규칙을 선택하세요.")
                return
            r = s["rules"][i]

            def nm(sp):
                return sp["image"] if sp and sp.get("image") else "(없음)"
            txt = f"[보이면] {nm(r['when'])}"
            if r["target"]:
                txt += f"   [누를 것] {nm(r['target'])}"
            if r["unless"]:
                txt += "   [건너뜀] " + ", ".join(nm(u) for u in r["unless"])
            if r["use_click_at"]:
                txt += f"   [좌표] {r['click_at'] or '지정 안 됨'}"
            if r.get("hold_key"):
                txt += f"   [키 유지] {r['hold_key']} {r['hold_sec']}초"
            lines = []
            label = {"when": "보이면", "target": "누를 것"}
            for k, sp in rule_specs(r):
                f = sp.get("image", "")
                if img_exists(f):
                    continue
                name = label.get(k, "건너뜀")
                # 같은 그림을 [보이면]/[누를 것]으로 쓰는 다른 규칙 찾기
                where = [f"{j + 1}번 [{label[kk]}]" for j, o in enumerate(s["rules"]) if o is not r
                         for kk in ("when", "target") if o[kk] and o[kk].get("image") == f]
                hint = f" → {', '.join(where)}에서 지정하면 같이 채워짐" if where else " → 이 규칙에서 📷로 지정"
                lines.append(f"✖ [{name}] {f or '(이름 없음)'} 없음{hint}")
            if r["use_click_at"] and not r["click_at"]:
                lines.append("✖ 좌표 없음 → 📍 좌표 지정")
            if r["max_tries"] > 0 and not r["fallback_at"] and not r["fallback_use_walk"]:
                lines.append("✖ 막히면 이동할 좌표 없음 → 📍 막히면 이동할 좌표")
            if lines:
                txt += "\n" + "\n".join(lines)
            info.set(txt)
        lb.bind("<<ListboxSelect>>", show_info)

        def capture_slot(slot, ask_point):
            i = cur()
            if i is None:
                messagebox.showinfo("알림", "규칙을 먼저 선택하세요.", parent=d)
                return
            r = s["rules"][i]
            if slot == "unless_new":
                sp = spec()
            else:
                sp = r[slot] or spec()
            base = os.path.splitext(sp.get("image", ""))[0] or \
                "규_" + "".join(c for c in r["memo"] if c.isalnum())[:12] + "_" + \
                {"when": "보이면", "target": "누를것", "unless_new": "건너뜀"}[slot]
            d.withdraw()
            self._watch_dialog = d

            def done(fname, ox=0, oy=0, ax=None, ay=None):
                d.deiconify()
                sp["image"] = fname
                sp["offset_x"], sp["offset_y"] = ox, oy
                if ask_point and ax is not None and not sp.get("free"):
                    sp["pos"] = [ax - ox, ay - oy]      # 이미지 중심 위치 (그 근처에서만 찾음)
                    sp["radius"] = 80
                if slot == "unless_new":
                    r["unless"].append(sp)
                else:
                    r[slot] = sp
                refresh(i)
            hint = {"when": "이게 보이면", "target": "누를 것", "unless_new": "이게 보이면 건너뜀"}[slot]
            self._start_capture(done, default_name=base, hint=f"{r['memo']} — {hint}", ask_point=ask_point)

        def capture_unless_existing():
            # 건너뜀 슬롯 중 이미지 없는 것부터 채우기
            i = cur()
            if i is None:
                return
            r = s["rules"][i]
            empty = [u for u in r["unless"] if not img_exists(u.get("image", ""))]
            if not empty:
                capture_slot("unless_new", False)
                return
            u = empty[0]
            d.withdraw()
            self._watch_dialog = d

            def done(fname, *a):
                d.deiconify()
                u["image"] = fname
                refresh(i)
            self._start_capture(done, default_name=os.path.splitext(u["image"])[0] or "규_건너뜀",
                                hint=f"{r['memo']} — 이게 보이면 건너뜀", ask_point=False)

        def set_click_at(fallback=False):
            i = cur()
            if i is None:
                return
            r = s["rules"][i]
            d.withdraw()
            self.root.withdraw()

            def tick(n):
                if n > 0:
                    self.root.after(1000, lambda: tick(n - 1))
                    return
                x, y = self.ms.position
                if fallback:
                    r["fallback_at"] = [int(x), int(y)]
                else:
                    r["click_at"] = [int(x), int(y)]
                    r["use_click_at"] = True
                self.root.deiconify()
                d.deiconify()
                refresh(i)
            messagebox.showinfo("좌표 지정", "확인을 누르고 5초 안에 누를 곳에 마우스를 올려 두세요.", parent=d)
            tick(5)

        def clear(slot):
            i = cur()
            if i is None:
                return
            r = s["rules"][i]
            if slot == "unless":
                r["unless"] = []
            elif slot == "click_at":
                r["use_click_at"], r["click_at"] = False, None
            else:
                r[slot] = None
            refresh(i)

        def settings():
            i = cur()
            if i is None:
                return
            r = s["rules"][i]
            e = tk.Toplevel(d)
            e.title(f"규칙 {i + 1} 설정")
            e.attributes("-topmost", True)
            e.grab_set()
            rows = [("이름", "memo", str, r["memo"]), ("쿨타임(초)", "cooldown", float, r["cooldown"]),
                    ("클릭 횟수 (1/2)", "clicks", int, r["clicks"]),
                    ("[보이면] 정확도", "w_thr", float, (r["when"] or spec())["threshold"]),
                    ("[보이면] 위치 범위 ±px (0=전체)", "w_rad", int, (r["when"] or spec())["radius"]),
                    ("[누를 것] 정확도", "t_thr", float, (r["target"] or spec())["threshold"]),
                    ("[누를 것] 위치 범위 ±px (0=전체)", "t_rad", int, (r["target"] or spec())["radius"]),
                    ("키 누르고 있기 (예: w+a, 비우면 안 씀)", "hold_key", str, r.get("hold_key", "")),
                    ("키 누르는 시간(초)", "hold_sec", float, r.get("hold_sec", 1.0)),
                    ("몇 번 눌러도 진행 안 되면 이동 (0=안 씀)", "max_tries", int, r.get("max_tries", 0)),
                    ("그때 이동 좌표 클릭 횟수", "fallback_times", int, r.get("fallback_times", 2)),
                    ("최대 실행 횟수 (0=무제한)", "max_fires", int, r.get("max_fires", 0)),
                    ("이 규칙 다음에만 (규칙 이름, 비우면 상관없음)", "after_rule", str, r.get("after_rule", ""))]
            vs = []
            for k, (lab, key, typ, val) in enumerate(rows):
                ttk.Label(e, text=lab).grid(row=k, column=0, sticky="w", padx=8, pady=2)
                v = tk.StringVar(value=str(val))
                ttk.Entry(e, textvariable=v, width=28 if typ is str else 8).grid(row=k, column=1, sticky="w",
                                                                                padx=8, pady=2)
                vs.append((key, typ, v))
            fin = tk.BooleanVar(value=r["finish"])
            ttk.Checkbutton(e, text="이 규칙을 실행하면 규칙 반복을 끝내고 다음 단계로", variable=fin).grid(
                row=len(rows), column=0, columnspan=2, sticky="w", padx=8)

            def ok():
                try:
                    vals = {key: typ(v.get()) for key, typ, v in vs}
                    if vals["hold_key"]:
                        parse_key_combo(vals["hold_key"])
                except ValueError as ex:
                    messagebox.showerror("오류", f"값을 확인하세요.\n{ex}", parent=e)
                    return
                r["memo"], r["cooldown"], r["clicks"] = vals["memo"], vals["cooldown"], vals["clicks"]
                r["hold_key"], r["hold_sec"] = vals["hold_key"], vals["hold_sec"]
                r["max_tries"], r["fallback_times"] = vals["max_tries"], vals["fallback_times"]
                r["max_fires"], r["after_rule"] = vals["max_fires"], vals["after_rule"].strip()
                for slot, tk_, rk in (("when", "w_thr", "w_rad"), ("target", "t_thr", "t_rad")):
                    if r[slot]:
                        r[slot]["threshold"] = vals[tk_]
                        r[slot]["radius"] = vals[rk] if r[slot].get("pos") else 0
                r["finish"] = bool(fin.get())
                e.destroy()
                refresh(i)
            ttk.Button(e, text="확인", command=ok).grid(row=len(rows) + 1, column=0, columnspan=2, pady=6)

        def add_rule():
            memo = simpledialog.askstring("규칙 추가", "규칙 이름 (예: 대화 끝내기 누르기)", parent=d)
            if memo:
                i = cur()
                pos = len(s["rules"]) if i is None else i + 1
                s["rules"].insert(pos, new_rule(memo, ""))
                refresh(pos)

        def delete_rule():
            i = cur()
            if i is not None and messagebox.askyesno("삭제", f"'{s['rules'][i]['memo']}' 규칙을 지울까요?", parent=d):
                del s["rules"][i]
                refresh(min(i, len(s["rules"]) - 1))

        def move(dlt):
            i = cur()
            if i is None or not 0 <= i + dlt < len(s["rules"]):
                return
            s["rules"][i], s["rules"][i + dlt] = s["rules"][i + dlt], s["rules"][i]
            refresh(i + dlt)

        def set_end():
            d.withdraw()
            self._watch_dialog = d

            def done(fname, *a):
                d.deiconify()
                s["end_image"] = fname
                refresh(cur())
            self._start_capture(done, default_name=time.strftime("끝표시_%m%d_%H%M%S"), hint="끝 표시",
                                ask_point=False)

        bf = ttk.Frame(d)
        bf.grid(row=0, column=1, sticky="n", padx=6, pady=6)
        btns = [("📷 [보이면] 지정", lambda: capture_slot("when", True)),
                ("📷 [누를 것] 지정", lambda: capture_slot("target", True)),
                ("📷 [건너뜀] 지정/추가", capture_unless_existing),
                ("📍 좌표 지정 (5초 뒤 마우스)", set_click_at),
                ("📍 막히면 이동할 좌표 (5초 뒤)", lambda: set_click_at(fallback=True)),
                None,
                ("[누를 것] 비우기", lambda: clear("target")),
                ("[건너뜀] 비우기", lambda: clear("unless")),
                ("좌표 비우기", lambda: clear("click_at")),
                ("⚙ 설정 (더블클릭)", settings),
                None,
                ("+ 규칙 추가", add_rule), ("▲ 위로", lambda: move(-1)), ("▼ 아래로", lambda: move(1)),
                ("삭제", delete_rule),
                None,
                ("📷 끝 표시 지정", set_end), ("끝 표시 지우기", lambda: (s.__setitem__("end_image", ""),
                                                                   refresh(cur())))]
        for b in btns:
            if b is None:
                ttk.Separator(bf).pack(fill="x", pady=3)
            else:
                ttk.Button(bf, text=b[0], command=b[1]).pack(fill="x", pady=1)
        lb.bind("<Double-1>", lambda e: settings())

        of = ttk.Frame(d)
        of.grid(row=3, column=0, columnspan=2, sticky="w", padx=8, pady=4)
        opts = [("최대 시간(분)", "max_minutes", float), ("아무 규칙도 안 맞으면 중단(초)", "idle_seconds", float),
                ("클릭 후 대기(초)", "after_click", float), ("메모", "memo", str)]
        ovs = []
        for k, (lab, key, typ) in enumerate(opts):
            ttk.Label(of, text=lab).grid(row=k // 2, column=(k % 2) * 2, sticky="w", pady=1, padx=(0, 4))
            v = tk.StringVar(value=str(s.get(key, "")))
            ttk.Entry(of, textvariable=v, width=26 if typ is str else 8).grid(row=k // 2, column=(k % 2) * 2 + 1,
                                                                             sticky="w", padx=(0, 16))
            ovs.append((key, typ, v))
        end_lbl = tk.StringVar(value=f"끝 표시: {s.get('end_image') or '없음'}")
        ttk.Label(of, textvariable=end_lbl, foreground="#0984e3").grid(row=2, column=0, columnspan=4, sticky="w")

        def close():
            try:
                for key, typ, v in ovs:
                    s[key] = typ(v.get())
            except ValueError:
                messagebox.showerror("오류", "숫자를 확인하세요.", parent=d)
                return
            self._watch_dialog = None
            d.destroy()
            self.refresh_list()
        ttk.Button(d, text="확인 (닫기)", command=close).grid(row=4, column=0, columnspan=2, pady=6)
        d.protocol("WM_DELETE_WINDOW", close)
        refresh(0)

    def add_step(self, step):
        if self.running:
            return
        sel = self.selected_indices()
        pos = len(self.steps) if not sel else sel[-1] + 1
        self.steps.insert(pos, step)
        self.refresh_list(keep_sel=False)
        self.tree.selection_set(str(pos))
        self.tree.see(str(pos))

    def add_text_step(self):
        t = simpledialog.askstring("글자 입력", "입력할 글자", parent=self.root)
        if t:
            self.add_step({"type": "type_text", "text": t})

    def add_key_step(self):
        t = simpledialog.askstring("키 누르기", "예: enter / tab / esc / space / ctrl+a", parent=self.root)
        if t:
            try:
                parse_key_combo(t)
            except ValueError as e:
                messagebox.showerror("오류", str(e))
                return
            self.add_step({"type": "key", "key": t})

    def add_sleep_step(self):
        v = simpledialog.askfloat("대기", "몇 초 기다릴까요?", parent=self.root, minvalue=0, initialvalue=1.0)
        if v is not None:
            self.add_step({"type": "sleep", "seconds": v})

    def move_step(self, d):
        """선택한 단계들을 한 칸씩 위(-1)/아래(+1)로 (여러 개 선택 가능)"""
        sel = self.selected_indices()
        if not sel or self.running:
            return
        if (d < 0 and sel[0] == 0) or (d > 0 and sel[-1] == len(self.steps) - 1):
            return   # 끝에 닿으면 멈춤 (순서 유지)
        order = sel if d < 0 else list(reversed(sel))
        for i in order:
            self.steps[i], self.steps[i + d] = self.steps[i + d], self.steps[i]
        self.refresh_list(keep_sel=False)
        self._select([i + d for i in sel])

    def delete_step(self):
        sel = self.selected_indices()
        if not sel or self.running:
            return
        if len(sel) > 1 and not messagebox.askyesno("삭제", f"선택한 {len(sel)}개 단계를 삭제할까요?"):
            return
        for i in reversed(sel):
            del self.steps[i]
        self.refresh_list(keep_sel=False)
        self._select([min(sel[0], len(self.steps) - 1)])

    def edit_step(self):
        idx = self.selected_index()
        if idx is None or self.running:
            return
        s = self.steps[idx]
        t = s["type"]
        if t == "watch":
            self.edit_watch(s)
            return
        if t == "smart":
            self.edit_smart(s)
            return
        fields = [("메모", "memo", str, s.get("memo", ""))]
        if t in IMAGE_STEPS:
            if s.get("pos"):
                fields += [("위치 확인 범위 ±px (0=전체화면)", "radius", int, s.get("radius", 120))]
            fields += [("최대 기다림(초)", "timeout", float, s.get("timeout", 20)),
                       ("정확도 0.5~0.99", "threshold", float, s.get("threshold", 0.85)),
                       ("클릭 위치 보정 X(px)", "offset_x", int, s.get("offset_x", 0)),
                       ("클릭 위치 보정 Y(px)", "offset_y", int, s.get("offset_y", 0))]
        elif t == "type_text":
            fields.append(("입력할 글자", "text", str, s.get("text", "")))
        elif t == "key":
            fields.append(("키", "key", str, s.get("key", "")))
        elif t == "sleep":
            fields.append(("초", "seconds", float, s.get("seconds", 1)))
        elif t == "clear":
            fields.append(("백스페이스 횟수", "count", int, s.get("count", 30)))
        elif t == "click_pos":
            fields += [("X", "x", int, "" if s.get("x") is None else s["x"]), ("Y", "y", int, "" if s.get("y") is None else s["y"])]
        elif t == "check_error":
            goto_no = self._find_step_by_image(s.get("goto_image", ""))
            fields += [("최대 기다림(초)", "timeout", float, s.get("timeout", 20)),
                       ("정확도 0.5~0.99", "threshold", float, s.get("threshold", 0.85)),
                       ("최대 재시도 횟수", "max_retries", int, s.get("max_retries", 10)),
                       ("실패 시 돌아갈 단계 번호", "_goto_no", int, (goto_no + 1) if goto_no is not None else "")]

        d = tk.Toplevel(self.root)
        d.title(f"{idx + 1}단계 수정 — {STEP_NAMES[t]}")
        d.attributes("-topmost", True)
        d.grab_set()
        vars_ = []
        for i, (lab, key, typ, val) in enumerate(fields):
            ttk.Label(d, text=lab).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            v = tk.StringVar(value=str(val))
            ttk.Entry(d, textvariable=v, width=40 if typ is str else 10).grid(row=i, column=1, sticky="w",
                                                                             padx=8, pady=3)
            vars_.append((key, typ, v))
        dbl = tk.BooleanVar(value=s.get("clicks", 1) == 2)
        fb = tk.BooleanVar(value=s.get("fallback", False))
        if t in ("click", "click_if") and s.get("pos"):
            ttk.Checkbutton(d, text="못 찾으면 녹화 좌표로 클릭 (그 자리가 비슷할 때만, 유사도 0.6↑)",
                            variable=fb).grid(row=len(fields) + 2, column=0, columnspan=2, sticky="w", padx=8)
        if t in ("click", "click_if", "click_pos"):
            ttk.Checkbutton(d, text="더블클릭", variable=dbl).grid(row=len(fields), column=0, columnspan=2)

        def ok():
            try:
                for key, typ, v in vars_:
                    if key == "_goto_no":
                        no = int(v.get()) - 1
                        if not (0 <= no < len(self.steps)) or self.steps[no]["type"] not in IMAGE_STEPS:
                            raise ValueError("돌아갈 단계는 '이미지 클릭' 단계 번호여야 합니다")
                        s["goto_image"] = self.steps[no]["image"]
                        continue
                    s[key] = typ(v.get())
                if t == "key":
                    parse_key_combo(s["key"])
                if t in IMAGE_STEPS or t == "check_error":
                    s["threshold"] = min(max(s["threshold"], 0.3), 0.999)
                if t in ("click", "click_if", "click_pos"):
                    s["clicks"] = 2 if dbl.get() else 1
                if s.get("pos"):
                    s["fallback"] = bool(fb.get())
            except ValueError as e:
                messagebox.showerror("오류", f"값을 확인하세요.\n{e}", parent=d)
                return
            d.destroy()
            self.refresh_list()
        ttk.Button(d, text="확인", command=ok).grid(row=len(fields) + 3, column=0, columnspan=2, pady=6)

    # ================= 캡처 =================
    def capture_new(self, step_type, delay=None):
        if self.running:
            return
        def done(fname, ox=0, oy=0, *_):
            st = img("", fname, t=step_type, timeout=5 if step_type == "click_if" else 20)
            st["offset_x"], st["offset_y"] = ox, oy
            self.add_step(st)
        self._start_capture(done, delay=delay, ask_point=step_type != "wait_img")

    def _find_step_by_image(self, image):
        for i, st in enumerate(self.steps):
            if st["type"] in IMAGE_STEPS and st.get("image") == image:
                return i
        return None

    def _choose_slot(self, s, then):
        d = tk.Toplevel(self.root)
        d.title("어떤 이미지를 지정할까요?")
        d.attributes("-topmost", True)
        d.grab_set()
        for key, desc, req in ERROR_SLOTS:
            ok = img_exists((s.get(key, "")))
            txt = f"{'✔' if ok else '✖'}  {desc}"
            ttk.Button(d, text=txt, width=42,
                       command=lambda k=key, h=desc: (d.destroy(), then(k, h))).pack(padx=10, pady=3)
        ttk.Label(d, text="에러 메시지는 게임에서 실제로 한 번 띄워서 캡처하세요",
                  foreground="#636e72").pack(padx=10, pady=6)

    def recapture_selected(self, delay=None, reuse=False):
        idx = self.selected_index()
        if idx is None or self.running or not step_images(self.steps[idx]):
            messagebox.showinfo("알림", "이미지 단계를 먼저 선택하세요.")
            return
        s = self.steps[idx]
        if s["type"] == "watch":
            self.edit_watch(s)
            return
        if s["type"] == "smart":
            self.edit_smart(s)
            return
        if s["type"] == "check_error":
            def capture_slot(key, hint):
                def done_slot(fname, ox=0, oy=0, *_):
                    s[key] = fname
                    self.refresh_list()
                    self.set_status(f"지정 완료: {hint}", "#55efc4")
                self._start_capture(done_slot, default_name=os.path.splitext(s.get(key, ""))[0], hint=hint,
                                    delay=delay)
            self._choose_slot(s, capture_slot)
            return

        def done(fname, ox=0, oy=0, ax=None, ay=None):
            s["image"] = fname
            s["offset_x"], s["offset_y"] = ox, oy
            if s.get("pos") and ax is not None:
                s["pos"] = [int(ax), int(ay)]   # 크로스체크 좌표도 새 위치로
            self.refresh_list(keep_sel=False)
            self._select([idx])   # 지정한 그 단계만 (다음 단계로 넘어가지 않음)
            self.set_status(f"{idx + 1}단계 이미지 지정 완료 ✔", "#55efc4")

        hint = f"{idx + 1}단계: {s.get('memo', '')}"
        if reuse and getattr(self, "_last_shot", None):
            shot, mon = self._last_shot
            self.root.withdraw()
            self._do_capture(done, os.path.splitext(s.get("image", ""))[0],
                             hint + "  (같은 화면 계속 — 이 화면에 없으면 ESC)", shot, mon,
                             s["type"] != "wait_img")
            return
        self._start_capture(done, default_name=os.path.splitext(s.get("image", ""))[0],
                            hint=hint, delay=delay, ask_point=s["type"] != "wait_img")

    def _start_capture(self, on_done, default_name="", hint="", delay=None, ask_point=False):
        if delay is None:
            try:
                delay = max(0, int(self.cap_delay.get()))
            except (tk.TclError, ValueError):
                delay = 0
        # 예전처럼: 이 창을 '바로' 숨겨서 포커스를 게임에 돌려준 뒤 찍음
        # (대기 시간을 주면 숨은 상태로 기다림 → 그동안 게임에서 ≡ 메뉴 같은 팝업을 열면 됨)
        self.root.withdraw()
        wait_ms = 350 + max(0, delay) * 1000
        self.root.after(wait_ms, lambda: self._grab_and_select(on_done, default_name, hint, ask_point))

    def _grab_and_select(self, on_done, default_name, hint, ask_point=False):
        with mss.mss() as sct:
            mon = sct.monitors[0]
            shot = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
        self._last_shot = (shot, mon)
        self.root.withdraw()
        self._do_capture(on_done, default_name, hint, shot, mon, ask_point)

    def _do_capture(self, on_done, default_name, hint, shot, mon, ask_point=False):
        import base64
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
        top.attributes("-topmost", True)
        cv = tk.Canvas(top, cursor="cross", highlightthickness=0, bg="black")
        cv.pack(fill="both", expand=True)
        # 찍어둔 화면을 멈춘 사진으로 보여줌 (팝업이 닫혀도 상관없음)
        ok, buf = cv2.imencode(".png", shot)
        photo = tk.PhotoImage(data=base64.b64encode(buf.tobytes()))
        top._photo = photo
        cv.create_image(0, 0, image=photo, anchor="nw")
        msg = f"[{hint}] " if hint else ""
        cv.create_rectangle(0, 0, mon["width"], 70, fill="black", stipple="gray50", outline="")
        banner = cv.create_text(mon["width"] // 2, 35,
                                text=f"{msg}① 매번 똑같이 보이는 부분을 드래그 (취소: ESC)",
                                fill="white", font=("맑은 고딕", 18, "bold"))
        st = {"x": 0, "y": 0, "rect": None, "phase": "select", "box": None}

        def finish(result=None):
            top.destroy()
            self.root.deiconify()
            if result:
                on_done(*result)
            else:
                self.set_status("캡처 취소", "#dfe6e9")
                wd = getattr(self, "_watch_dialog", None)
                if wd is not None:
                    try:
                        wd.deiconify()
                    except tk.TclError:
                        pass

        def save(px=None, py=None):
            x1, y1, x2, y2 = st["box"]
            cx, cy = x1 + (x2 - x1) // 2, y1 + (y2 - y1) // 2
            ox, oy = (0, 0) if px is None else (px - cx, py - cy)
            top.attributes("-alpha", 0.0)
            name = default_name
            if not name:
                name = simpledialog.askstring("이름", "이미지 이름", parent=top,
                                              initialvalue=time.strftime("img_%m%d_%H%M%S"))
            if not name:
                finish()
                return
            fname = "".join(c for c in name if c not in '\\/:*?"<>|') + ".png"
            imwrite(img_path(fname), shot[y1:y2, x1:x2])
            finish((fname, int(ox), int(oy), mon["left"] + cx + int(ox), mon["top"] + cy + int(oy)))

        def press(e):
            if st["phase"] == "point":
                cv.create_oval(e.x - 6, e.y - 6, e.x + 6, e.y + 6, outline="yellow", width=3)
                top.update()
                save(e.x, e.y)
                return
            st["x"], st["y"] = e.x, e.y
            st["rect"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2)

        def drag(e):
            if st["phase"] == "select" and st["rect"]:
                cv.coords(st["rect"], st["x"], st["y"], e.x, e.y)

        def release(e):
            if st["phase"] != "select":
                return
            x1, x2 = sorted((st["x"], e.x))
            y1, y2 = sorted((st["y"], e.y))
            if x2 - x1 < 6 or y2 - y1 < 6:
                finish()
                return
            st["box"] = (x1, y1, x2, y2)
            if not ask_point:
                save()
                return
            # ② 실제로 클릭할 지점 고르기 (영역 밖도 가능: 예) '아이디' 글자를 찍고 옆의 입력칸 클릭)
            st["phase"] = "point"
            cv.itemconfigure(banner, text=f"{msg}② 실제로 클릭할 지점을 찍으세요  (Enter·우클릭 = 선택 영역 가운데)")

        cv.bind("<ButtonPress-1>", press)
        cv.bind("<B1-Motion>", drag)
        cv.bind("<ButtonRelease-1>", release)
        cv.bind("<ButtonPress-3>", lambda e: save() if st["phase"] == "point" else None)
        top.bind("<Return>", lambda e: save() if st["phase"] == "point" else None)
        top.bind("<Escape>", lambda e: finish())
        top.focus_force()

    def test_find(self):
        idx = self.selected_index()
        if idx is None or self.steps[idx]["type"] not in IMAGE_STEPS:
            messagebox.showinfo("알림", "이미지 단계를 선택하세요.")
            return
        s = self.steps[idx]
        tpl = imread_gray(img_path(s["image"]))
        if tpl is None:
            messagebox.showerror("오류", "이 단계는 아직 이미지가 지정되지 않았습니다.")
            return
        ox, oy = s.get("offset_x", 0), s.get("offset_y", 0)
        if s.get("pos") and s.get("radius", 120) > 0:
            x, y, score = find_near(tpl, s.get("threshold", 0.85), s["pos"][0] - ox, s["pos"][1] - oy,
                                    s.get("radius", 120))
        else:
            x, y, score = find_on_screen(tpl, s.get("threshold", 0.85))
        if x is None:
            self.set_status(f"못 찾음 (최고 일치도 {score:.2f})", "#fab1a0")
        else:
            self.ms.position = (x + s.get("offset_x", 0), y + s.get("offset_y", 0))
            self.set_status(f"찾음! 일치도 {score:.2f} — 마우스를 옮겨둠", "#55efc4")

    # ================= 실행 =================
    def _on_key(self, key):
        if key == keyboard.Key.f7:
            self.ui(self.toggle_teach)
            return
        # F4 (좌표 클릭 지정) 핫키는 뺌 — 실수로 눌러 좌표가 바뀌는 일 방지
        if key == keyboard.Key.f6 and self.collecting:
            threading.Thread(target=self._save_scene, daemon=True).start()   # 포커스 안 건드리고 저장
            return
        if key == keyboard.Key.f6:
            if not self.teaching and not self.running:
                self.ui(lambda: self.recapture_selected(delay=0))
            return
        if self.teaching and key not in (keyboard.Key.f8, keyboard.Key.f9, keyboard.Key.f10):
            self.teach_q.put(("key", key))
            return
        if key == keyboard.Key.f8:
            self.ui(self.stop)
        elif key == keyboard.Key.f10:
            self.ui(self.start)
        elif key == keyboard.Key.f9:
            self.ui(self.start_from_selected)

    def _record_pos(self, x, y):
        sel = self.selected_indices()
        if len(sel) == 1 and self.steps[sel[0]]["type"] == "click_pos":
            i = sel[0]
            st = self.steps[i]
            st["x"], st["y"] = x, y
            self.refresh_list(keep_sel=False)
            nxt = next((j for j in range(i + 1, len(self.steps)) if pos_missing(self.steps[j])), None)
            if nxt is not None:
                self._select([nxt])
                self.set_status(f"{i + 1}단계 좌표 저장 ✔  다음: {nxt + 1}단계 '{self.steps[nxt].get('memo', '')}' "
                                f"위에 마우스 올리고 F4", "#ffeaa7")
            else:
                self._select([i])
                self.set_status(f"{i + 1}단계 좌표 ({x}, {y}) 저장 ✔", "#55efc4")
        else:
            self.add_step({"type": "click_pos", "x": x, "y": y, "clicks": 1, "memo": ""})
            self.set_status(f"좌표 클릭 ({x}, {y}) 추가 — 더블클릭해서 메모를 붙이세요", "#55efc4")

    # ================= 스마트 재생 =================
    def wrap_smart(self, a, b, memo=None):
        """steps[a:b] (녹화된 클릭/키 입력)을 '스마트 재생' 단계 하나로 묶기"""
        items = []
        prev_t = None
        for st in self.steps[a:b]:
            if st["type"] not in ("click", "click_if", "key", "type_text", "sleep", "click_pos"):
                continue
            it = dict(st)
            t = it.pop("t", None)
            it["gap"] = round(t - prev_t, 2) if (t is not None and prev_t is not None) else 2.0
            if t is not None:
                prev_t = t
            items.append(it)
        if not items:
            messagebox.showinfo("알림", "묶을 동작이 없습니다.")
            return
        smart = {"type": "smart", "memo": memo or f"스마트 재생 ({len(items)}개 동작)", "items": items,
                 "window": 6, "fallback_factor": 1.5, "fallback_min": 4.0, "idle_seconds": 120,
                 "after_click": 0.5, "assist": default_assist(), "always": default_always()}
        self.steps[a:b] = [smart]
        self.refresh_list(keep_sel=False)
        self._select([a])

    def wrap_selected_smart(self):
        sel = self.selected_indices()
        if len(sel) < 2 or self.running:
            messagebox.showinfo("알림", "묶을 녹화 단계들을 Shift+클릭으로 범위 선택하세요.")
            return
        if sel != list(range(sel[0], sel[-1] + 1)):
            messagebox.showinfo("알림", "연속된 단계만 묶을 수 있습니다.")
            return
        self.wrap_smart(sel[0], sel[-1] + 1)

    def unwrap_smart(self, idx):
        st = self.steps[idx]
        items = [dict(it) for it in st.get("items", [])]
        for it in items:
            it.pop("gap", None)
        self.steps[idx:idx + 1] = items
        self.refresh_list(keep_sel=False)
        self._select(list(range(idx, idx + len(items))))

    def edit_smart(self, s):
        d = tk.Toplevel(self.root)
        d.title("스마트 재생 설정")
        d.attributes("-topmost", True)
        d.grab_set()
        n_click = sum(1 for it in s["items"] if it["type"] in IMAGE_STEPS)
        ttk.Label(d, text=f"녹화된 동작 {len(s['items'])}개 (그림으로 찾는 클릭 {n_click}개)").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=4)
        rows = [("메모", "memo", str),
                ("앞으로 몇 개까지 같이 볼지 (순서가 바뀌어도 따라감)", "window", int),
                ("안 보이면 '녹화 때 걸린 시간 × 이 배수' 기다렸다가 녹화 위치 클릭 (0=안 함)",
                 "fallback_factor", float),
                ("  └ 최소 기다림(초)", "fallback_min", float),
                ("아무것도 진행 안 되면 중단(초)", "idle_seconds", float),
                ("클릭 후 대기(초)", "after_click", float),
                ("다음 동작이 이 시간(초) 안 보이면 도움 규칙 사용", "assist_after", float)]
        s.setdefault("assist_after", (s.get("assist") or {}).get("after", 8.0))
        vs = []
        for k, (lab, key, typ) in enumerate(rows, 1):
            ttk.Label(d, text=lab).grid(row=k, column=0, sticky="w", padx=8, pady=2)
            v = tk.StringVar(value=str(s.get(key, "")))
            ttk.Entry(d, textvariable=v, width=30 if typ is str else 8).grid(row=k, column=1, sticky="w", padx=8)
            vs.append((key, typ, v))

        def ok():
            try:
                for key, typ, v in vs:
                    s[key] = typ(v.get())
            except ValueError:
                messagebox.showerror("오류", "숫자를 확인하세요.", parent=d)
                return
            d.destroy()
            self.refresh_list()

        def assist():
            s.setdefault("assist", default_assist())
            d.destroy()
            self.edit_watch(s["assist"])

        def always():
            s.setdefault("always", default_always())
            d.destroy()
            self.edit_watch(s["always"])

        def unwrap():
            if messagebox.askyesno("풀기", "다시 낱개 단계로 풀까요? (하나씩 고치거나 지울 때)", parent=d):
                d.destroy()
                self.unwrap_smart(self.steps.index(s))
        bf = ttk.Frame(d)
        bf.grid(row=len(rows) + 1, column=0, columnspan=2, pady=6)
        ttk.Button(bf, text="확인", command=ok).pack(side="left", padx=4)
        ttk.Button(bf, text="⚡ 항상 규칙 (보이면 바로)", command=always).pack(side="left", padx=4)
        ttk.Button(bf, text="🛟 막혔을 때 도움 규칙", command=assist).pack(side="left", padx=4)
        ttk.Button(bf, text="낱개로 풀기", command=unwrap).pack(side="left", padx=4)

    @staticmethod
    def _smart_groups(items, templates):
        """같은 자리에서 같은 그림을 여러 번 누른 것 = '반복 동작' (대화 끝내기, [완료] 등)"""
        clicks = [k for k, it in enumerate(items) if it["type"] in IMAGE_STEPS and it.get("pos")]
        group_of = {}
        groups = []
        for k in clicks:
            if k in group_of:
                continue
            g = [k]
            a = items[k]
            ta = templates[a["image"]]
            for j in clicks:
                if j <= k or j in group_of:
                    continue
                b = items[j]
                if abs(a["pos"][0] - b["pos"][0]) > 15 or abs(a["pos"][1] - b["pos"][1]) > 15:
                    continue
                tb = templates[b["image"]]
                if ta.shape != tb.shape:
                    continue
                if cv2.matchTemplate(ta, tb, cv2.TM_CCOEFF_NORMED)[0][0] > 0.9:
                    g.append(j)
                    group_of[j] = len(groups)
            group_of[k] = len(groups)
            groups.append(g)
        common = [g[0] for g in groups if len(g) >= 2]
        repeat = {k for g in groups if len(g) >= 2 for k in g}
        return common, repeat

    def _rule_ok(self, r, now, used, fired_count, fired_names):
        """쿨타임 / 최대 횟수 / '이 규칙 다음에만' 조건 확인"""
        if now - used < r["cooldown"]:
            return False
        if r.get("max_fires", 0) and fired_count >= r["max_fires"]:
            return False
        if r.get("after_rule") and r["after_rule"] not in fired_names:
            return False
        return True

    def _run_smart(self, s, templates):
        """스마트 재생: ① 규칙(보이면 바로) → ② 녹화 동작 → ③ 반복 동작 → ④ 도움 규칙 → ⑤ 녹화 위치 클릭.
        막혀도 멈추지 않고 계속 확인. '끝' 규칙이 실행되거나 최대 시간이 지나면 다음 단계로."""
        self._tele_here = False          # 계정마다: 아직 지저성 마을인지 모름
        items = s.get("items", [])
        window = max(1, int(s.get("window", 6)))
        factor = float(s.get("fallback_factor", 1.5))
        fmin = float(s.get("fallback_min", 4.0))
        idle = float(s.get("idle_seconds", 0))          # 0 = 절대 안 멈춤
        max_sec = float(s.get("max_minutes", 90)) * 60
        after = float(s.get("after_click", 0.5))
        common, repeat = self._smart_groups(items, templates) if items else ([], set())
        stages = [sg for sg in (s.get("stages") or []) if sg.get("name")]
        stage_of = {}
        for sg in stages:
            for m in sg.get("rules", []):
                stage_of.setdefault(m, set()).add(sg["name"])
        stage_cur = {}
        self._stage_mark = None
        quest_tr = {"sig": None, "t": time.perf_counter()}
        town = {"on": False, "t": 0.0}
        common_used = {}
        assist_rules = [r for r in (norm_rule(r) for r in (s.get("assist") or {}).get("rules", []))
                        if rule_ready(r, templates)]
        always_rules = [r for r in (norm_rule(r) for r in (s.get("always") or {}).get("rules", []))
                        if rule_ready(r, templates)]
        used = {}
        fired_count = {}
        sticky = {}
        pend = {}
        confirm_sec = float(s.get("confirm_sec", 0))
        fired_time = {}
        stuck = {"stage": 0, "t": 0.0}
        _dbg = {}                  # 걷기 규칙이 왜 안 움직였는지 한 번씩만 기록
        recent_fires = []          # (시각, 규칙 이름) — 같은 버튼만 계속 누르는지 보기
        kill_burst_rules = [r for r in always_rules if r.get("kill_burst")]
        name_cnt = {}                 # 규칙 이름별 눌린 횟수
        fired_names = set()
        if DIST and SMALL and str(s.get("memo", "")).startswith("시나리오2"):
            # 640: 출석·우편은 고정 자리로 먼저 끝냄 → 그 규칙들은 '이미 함'으로
            def _flog(m):
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + m + "\n")
                except Exception:
                    pass
            UI_K["k"] = 1.0
            _SMALL_SC.clear()
            if self._fixed640_mail(_flog):
                for _m in FIXED_DONE_RULES:
                    fired_names.add(_m)
                    fired_time[_m] = time.perf_counter() - 60
            UI_K["k"] = float(getattr(self, "_f640_K", None) or 1.0)
            # 거래 안 했는데 '다이아 0'·'MAX'가 잘못 보여서 게임 끄는 것 막기:
            #  MAX는 거래창 다이아 칸을 누른 뒤에만 · 화면 다이아 0 보고 바로 끄는 규칙은 뺌 (MAX 후 0이면 끔)
            always_rules = [r for r in always_rules if r.get("memo") != "보낼 다이아 0 → 클라이언트 X"]
            for _r in always_rules:
                if _r.get("memo") == "숫자판: MAX" and not _r.get("after_rule"):
                    _r["after_rule"] = "거래창: 다이아 계산기"
            if getattr(self, "_f640_K", None) == 1.25:
                # 이 PC는 게임 안 UI가 1.25배 → 거래 버튼 '좁은 고정 칸'이 어긋남 → 게임 화면 전체에서 찾기
                _KEEPFIX = {"마_개인거래.png", "마_A잠금.png", "마_A거래.png", "노_거래창X.png"}   # 거래창은 크기 같음

                _TOPRIGHT = {"마_메뉴X.png", "마_메뉴버튼.png", "마_출석체크.png", "마_우편함.png", "마_우편함2.png"}

                def _unfix(o):
                    if isinstance(o, dict):
                        if o.get("_fix640") and o.get("image") in _TOPRIGHT and o.get("area"):
                            # 오른쪽 위 메뉴는 크게 나와도 오른쪽 위 기준 → 칸만 큰 UI 자리로 옮김
                            ax0, ay0, ax1, ay1 = o["area"]
                            cx, cy, hw, hh = (ax0 + ax1) / 2 - 6, (ay0 + ay1) / 2 - 36, (ax1 - ax0) / 2, (ay1 - ay0) / 2
                            cx, cy = 640 - (640 - cx) * 1.25, cy * 1.25
                            o["area"] = [int(cx + 6 - hw * 1.25), int(cy + 36 - hh * 1.25),
                                         int(cx + 6 + hw * 1.25), int(cy + 36 + hh * 1.25)]
                            o["threshold"] = max(float(o.get("threshold", 0.8)), 0.8)
                        elif o.get("_fix640") and o.get("image") not in _KEEPFIX and o.pop("_fix640", None):
                            if o.get("area"):
                                # 찾는 칸은 그대로 두고 넓히기만 (칸을 없애면 다른 곳의 비슷한 글자를 잘못 봄)
                                ax0, ay0, ax1, ay1 = o["area"]
                                mx, my = (ax0 + ax1) / 2, (ay0 + ay1) / 2
                                hw, hh = (ax1 - ax0) / 2 * 1.3 + 15, (ay1 - ay0) / 2 * 1.3 + 15
                                o["area"] = [int(mx - hw), int(my - hh), int(mx + hw), int(my + hh)]
                            o["threshold"] = max(float(o.get("threshold", 0.8)), 0.78)
                        for _v in o.values():
                            _unfix(_v)
                    elif isinstance(o, list):
                        for _v in o:
                            _unfix(_v)
                _unfix(always_rules)
                _unfix(assist_rules)
        also_block = {}
        tries = {}
        assist_after = float(s.get("assist_after", (s.get("assist") or {}).get("after", 8.0)))
        ptr = 0
        start = last_progress = last_real = time.perf_counter()
        sct = mss.mss()

        def status(msg):
            self.ui(lambda m=msg: self.set_status(m, "#74b9ff"))

        def walk_point(r, pool):
            if r.get("fallback_at"):
                return r["fallback_at"]
            if r.get("fallback_use_walk") and r["when"]:
                for o in pool:
                    if o is not r and o["use_click_at"] and o["click_at"] and o["when"] \
                            and o["when"]["image"] == r["when"]["image"]:
                        return o["click_at"]
            return None
        # ---- 게임 창만 찾기 (기준 그림 = 창 제목 '리니지M') : 빠르고, 뒤에 있는 다른 창과 헷갈리지 않음 ----
        anchor = s.get("roi_anchor", "") or "규_기준_타이틀.png"
        anchor_tpl = templates.get(anchor) if anchor else None
        if anchor_tpl is None and anchor and img_exists(anchor):
            anchor_tpl = imread_gray(img_path(anchor))      # 규칙에 없어도 기준 그림은 읽음
        rb = s.get("roi_box", [-70, -26, 1300, 760])
        roi = {"box": None, "checked": 0.0, "excluded": []}
        excl_tpls = []
        for ex_name in s.get("exclude_titles", ["제외_악몽.png"]):
            if img_exists(ex_name):
                excl_tpls.append(imread_gray(img_path(ex_name)))
        loop_n = 0
        log_path = os.path.join(BASE_DIR, "실행기록.txt")

        def log(msg):
            try:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + msg + "\n")
            except Exception:
                pass

        all_always = (s.get("always") or {}).get("rules", [])
        skipped = [r.get("memo", "") for r in all_always if not rule_ready(norm_rule(r), templates)]
        log(f"===== 스마트 재생 시작: 규칙 {len(always_rules)}개 사용 / 그림 없어서 건너뜀 {len(skipped)}개"
            f" (그림 폴더: {IMG_DIR})")
        for m in skipped:
            log(f"   건너뜀(그림 없음): {str(m).replace('Pplhmlze', '통장') if DIST else m}")
        if skipped:
            status(f"⚠ 그림이 없는 규칙 {len(skipped)}개 건너뜀 — images 폴더 확인 (실행기록.txt)")

        def grab_frame():
            t = time.perf_counter()
            if anchor_tpl is not None and (roi["box"] is None or t - roi["checked"] > 4):
                mon = sct.monitors[0]
                full = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2GRAY)
                r_ = cv2.matchTemplate(full, anchor_tpl, cv2.TM_CCOEFF_NORMED)
                roi["checked"] = t
                ah, aw = anchor_tpl.shape[:2]
                cands = []                       # 리니지 창이 여러 개면 후보 여러 개
                excluded = []                    # 본캐 창 (제목에 '악몽' 등) → 건드리지 않음
                for _ in range(8):
                    _, mv_, _, lc = cv2.minMaxLoc(r_)
                    if mv_ < 0.85:
                        break
                    c_ = (mon["left"] + lc[0] + aw // 2, mon["top"] + lc[1] + ah // 2)
                    r_[max(0, lc[1] - ah):lc[1] + ah, max(0, lc[0] - aw):lc[0] + aw] = -1
                    is_ex = False
                    for ex_tpl in excl_tpls:
                        fx, fy = lc[0] + aw // 2, lc[1] + ah // 2
                        sub = full[max(0, fy - 14):fy + 14, max(0, fx + 30):fx + 140]
                        if sub.shape[0] >= ex_tpl.shape[0] and sub.shape[1] >= ex_tpl.shape[1] and \
                                cv2.minMaxLoc(cv2.matchTemplate(sub, ex_tpl, cv2.TM_CCOEFF_NORMED))[1] >= 0.8:
                            is_ex = True
                    if is_ex:
                        excluded.append(c_)
                    else:
                        cands.append(c_)
                roi["excluded"] = excluded
                pick = None
                # ⓪ 모니터 가운데 큰 게임 창(새 계정 창)이 있으면 → 그 창 것만 (작게 줄인 본캐·ewfw 창 제외)
                nrc = self._new_client_rect()
                if not nrc and sys.platform == "win32" and getattr(self, "_client_hwnd", None):
                    # 이번 계정 게임 창이 닫힘(거래 끝나고 종료 등) → 다른 창(ewfw·본캐)으로 옮겨가지 않고 이 단계 끝
                    if not self._client_alive():
                        log("이번 계정 게임 창이 닫힘 → 이 단계 끝 (ewfw·본캐 창은 안 건드림)")
                        return True
                if not nrc and DIST and roi.get("anchor"):
                    cands = [roi["anchor"]]       # 이번 계정 창을 잠깐 못 잡아도 통장·다른 창으로 안 옮겨감
                if nrc:
                    ins0 = [c for c in cands if nrc[0] - 5 <= c[0] <= nrc[2] and nrc[1] - 5 <= c[1] <= nrc[1] + 60]
                    if ins0:
                        cands = ins0
                    else:
                        # 제목 글자를 못 찾아도 창 위치로 기준점 계산 (제목 '리니지M' 글자 = 창 왼쪽 위 + (66, 19))
                        cands = [(nrc[0] + 66, nrc[1] + 19)]
                mv = 1.0 if cands else 0.0
                if len(cands) > 1:
                    def inside(c, L, T, R2, B2):
                        return L <= c[0] <= R2 and T <= c[1] <= B2
                    # ① 지금 앞에 떠 있는(활성) 창 안의 것
                    fg = foreground_rect()
                    if fg:
                        ins = [c for c in cands if inside(c, *fg)]
                        if len(ins) == 1:
                            pick = ins[0]
                    # ② 방금까지 쓰던 창과 가장 가까운 것
                    if pick is None and roi.get("anchor"):
                        ax_, ay_ = roi["anchor"]
                        pick = min(cands, key=lambda c: (c[0] - ax_) ** 2 + (c[1] - ay_) ** 2)
                    # ③ 마우스가 올라가 있는 창
                    if pick is None:
                        mx, my = self.ms.position
                        ins = [c for c in cands if inside((mx, my), c[0] + rb[0], c[1] + rb[1],
                                                          c[0] + rb[2], c[1] + rb[3])]
                        if ins:
                            pick = ins[0]
                elif cands:
                    pick = cands[0]
                if pick is None and cands:
                    pick = cands[0]
                if pick is not None:
                    roi["anchor"] = pick
                    cx, cy = pick
                    L = max(mon["left"], cx + rb[0])
                    T = max(mon["top"], cy + rb[1])
                    R_ = min(mon["left"] + mon["width"], cx + rb[2])
                    B_ = min(mon["top"] + mon["height"], cy + rb[3])
                    new_box = {"left": int(L), "top": int(T), "width": int(R_ - L), "height": int(B_ - T)}
                    if new_box != roi["box"]:
                        log(f"게임 창 찾음: {new_box}")
                        if not LAPTOP and sys.platform == "win32" and not getattr(self, "_dpi_warned", False):
                            # 게임 창이 있는 모니터의 화면 배율 (100%가 아니면 그림이 안 맞음)
                            try:
                                import ctypes.wintypes
                                _pt = ctypes.wintypes.POINT(int(cx), int(cy))
                                _hm = ctypes.windll.user32.MonitorFromPoint(_pt, 2)
                                _dx, _dy = ctypes.c_uint(), ctypes.c_uint()
                                ctypes.windll.shcore.GetDpiForMonitor(_hm, 0, ctypes.byref(_dx), ctypes.byref(_dy))
                                if _dx.value and _dx.value != 96:
                                    self._dpi_warned = True
                                    log(f"⚠ 게임 창이 있는 모니터의 화면 배율이 {round(_dx.value / 96 * 100)}% → 100%로 바꿔야 그림을 찾을 수 있어요")
                            except Exception:
                                pass
                    roi["box"] = new_box
                else:
                    if roi["box"] is not None:
                        log("게임 창 기준 그림을 못 찾음 → 화면 전체에서 찾기")
                    roi["box"] = None
            box = roi["box"] or sct.monitors[0]
            raw_ = np.array(sct.grab(box))
            extra = {"raw": raw_, "scene_org": None}
            if roi["box"] and roi.get("anchor"):
                ax_, ay_ = roi["anchor"]
                # 장면 사진(게임 영역) 왼쪽 위 = 기준점 중심 - (60, 16)
                extra["scene_org"] = (ax_ - 60 - box["left"], ay_ - 16 - box["top"])

            def getB():
                mon = sct.monitors[0]
                rawb = np.array(sct.grab(mon))
                boxes = [roi["box"]] if roi["box"] else []
                for ex in roi.get("excluded", []):      # 본캐 창도 가림
                    boxes.append({"left": ex[0] + rb[0], "top": ex[1] + rb[1],
                                  "width": rb[2] - rb[0], "height": rb[3] - rb[1]})
                for b in boxes:
                    xa, ya = b["left"] - mon["left"], b["top"] - mon["top"]
                    rawb[max(0, ya):max(0, ya + b["height"]), max(0, xa):max(0, xa + b["width"])] = 0
                # 받는 캐릭터 창(다른 리니지M 창) 안만 남기고 나머지(유튜브·바탕화면 등)는 가림
                brs = self._b_window_rects()
                if brs:
                    keep = np.zeros(rawb.shape[:2], bool)
                    for (l_, t_, r_, b_) in brs:
                        keep[max(0, t_ - mon["top"]):max(0, b_ - mon["top"]),
                             max(0, l_ - mon["left"]):max(0, r_ - mon["left"])] = True
                    rawb[~keep] = 0
                    # 받는 창 부분만 잘라서 찾음 (모니터 전체보다 훨씬 빠름 → 거래 버튼 빨리 누름)
                    x0 = max(0, min(r[0] for r in brs) - mon["left"] - 2)
                    y0 = max(0, min(r[1] for r in brs) - mon["top"] - 2)
                    x1 = min(rawb.shape[1], max(r[2] for r in brs) - mon["left"] + 2)
                    y1 = min(rawb.shape[0], max(r[3] for r in brs) - mon["top"] + 2)
                    if x1 - x0 > 50 and y1 - y0 > 50:
                        rawc = np.ascontiguousarray(rawb[y0:y1, x0:x1])
                        return (cv2.cvtColor(rawc, cv2.COLOR_BGRA2GRAY), mon["left"] + x0, mon["top"] + y0, {"raw": rawc})
                return (cv2.cvtColor(rawb, cv2.COLOR_BGRA2GRAY), mon["left"], mon["top"], {"raw": rawb})
            extra["getB"] = getB
            return (cv2.cvtColor(raw_, cv2.COLOR_BGRA2GRAY), box["left"], box["top"], extra)

        _rc = self._new_client_rect()
        if _rc and res_wrong(_rc[2] - _rc[0]):
            # 창이 아직 큼 = 해상도가 안 바뀜 → 여기서 직접 1280x720으로 바꿔봄
            log(f"게임 창이 큼 (가로 {_rc[2] - _rc[0]}) → 해상도 800x450으로 바꾸기 시도")
            self._ensure_1280(log)
        if self._close_res_panel():
            log("해상도 설정판이 열려 있어서 [취소]로 닫음")
        self._activate_new_client()
        _rc = self._new_client_rect()
        if _rc and _rc[2] - _rc[0] >= 1000:
            log(f"⛔ 게임 창이 800x450보다 큼 (가로 {_rc[2] - _rc[0]}) → 해상도가 안 바뀜 · 이 계정은 그만")
            return f"게임 창이 800x450보다 큼 (가로 {_rc[2] - _rc[0]}px) — 해상도 변경 실패"
        if float(s.get("start_delay", 0)) > 0:
            status(f"⏳ {s['start_delay']}초 기다린 뒤 시작 (화면 안정)")
            self._wait(float(s["start_delay"]))
        try:
            while not self.stop_flag.is_set():
                if self._corner():
                    return True
                now = time.perf_counter()
                if now - start > max_sec:
                    return True
                frame = grab_frame()
                if frame is True:        # 이번 계정 게임 창이 닫힘 → 이 단계 끝
                    return True
                cache = {}
                # ---- 막힘 대처: 1분 동안 아무 규칙도 안 눌림 → 기록 저장 → ESC → [메인] → 가운데 → 게임 끄고 다음 계정
                last_any = max(fired_time.values(), default=start)
                if stuck["stage"] and last_any > stuck["t"]:
                    log("✅ 막힘 풀림 → 평소대로 진행")
                    stuck["stage"] = 0
                # ---- 같은 버튼(1~2개)만 2분 넘게 계속 누름 = 게임이 안 넘어감 (게임 자체 버그 등) → 게임 끄고 다음 계정
                #      (이 계정은 맨 뒤에서 한 번 더 → 또 그러면 오늘은 건너뜀)
                if getattr(self, "_srv_flag", False):
                    return "server_down"
                force_kill = False
                if recent_fires:
                    recent_fires[:] = [x for x in recent_fires if now - x[0] <= 150]
                    if len(recent_fires) >= 30 and recent_fires and now - recent_fires[0][0] >= 120 \
                            and len({m for _, m in recent_fires}) <= 2:
                        names = " / ".join(sorted({m for _, m in recent_fires}))
                        log(f"⛔ 같은 버튼만 2분 넘게 반복 ({names}) → 게임 끄고 다음 계정")
                        recent_fires.clear()
                        force_kill = True
                if not force_kill and recent_fires:
                    # 게임이 꼬여서 같은 안내만 계속 뜨는 규칙 (예: 소지품이 열려 있는데 '소지품 버튼을 눌러주세요')
                    for _kr in kill_burst_rules:
                        _kn, _ks = _kr["kill_burst"]
                        if sum(1 for _t, _m in recent_fires if _m == _kr["memo"] and now - _t <= _ks) >= _kn:
                            log(f"⛔ '{_kr['memo']}' {_ks}초 안에 {_kn}번 → 게임이 꼬임 → 게임 끄고 다음 계정")
                            recent_fires.clear()
                            force_kill = True
                            break
                if not s.get("no_stuck_guard") or force_kill:
                    gl, gt, so = frame[1], frame[2], frame[3].get("scene_org")
                    def scr(sx, sy):
                        if so is None:
                            return None
                        if SMALL:
                            sx, sy = (sx - 160, sy) if sy < 31 else gs_xy(sx, sy)   # 제목줄은 그대로 · 게임 화면은 0.8배
                        return int(gl + so[0] + sx), int(gt + so[1] + sy)
                    since = now - (stuck["t"] if stuck["stage"] else last_any)
                    # 배포판 시나리오2(출석·우편·거래)는 오래 기다릴 일이 없음 → 20초만 멈춰도 ESC로 풀어봄
                    _stuck_sec = 20 if (DIST and str(s.get("memo", "")).startswith("시나리오2")) else 60
                    if stuck["stage"] == 0 and since > _stuck_sec and not force_kill:
                        self._save_stuck(frame, s.get("memo", ""), log_path)
                        if self._server_lost_check("(1분 막힘)"):
                            self._srv_flag = True
                            return "server_down"
                        log(f"⛔ {_stuck_sec}초 동안 아무것도 못 누름 → 막힘 기록 저장 · ESC 눌러봄")
                        if self._keys_ok():
                            self._tap(keyboard.Key.esc)
                        stuck.update(stage=1, t=now)
                        continue
                    if stuck["stage"] == 1 and since > 10 and not force_kill:
                        mt = imread_gray(img_path("규_메인.png")) if img_exists("규_메인.png") else None
                        hit = None
                        if mt is not None and mt.shape[0] <= frame[0].shape[0] and mt.shape[1] <= frame[0].shape[1]:
                            _r = cv2.matchTemplate(frame[0], mt, cv2.TM_CCOEFF_NORMED)
                            _, _mv, _, _ml = cv2.minMaxLoc(_r)
                            if _mv >= 0.85:
                                hit = (gl + _ml[0] + mt.shape[1] // 2 + 37, gt + _ml[1] + mt.shape[0] // 2)
                        if hit:
                            log("⛔ 막힘 → 좌측 [메인] 퀘스트 클릭")
                            self._click(*hit, 1)
                        stuck.update(stage=2, t=now)
                        continue
                    if stuck["stage"] == 2 and since > 10 and not force_kill:
                        c = scr(408, 257)          # 게임 화면 가운데 (800x450 창 기준)
                        if c:
                            log("⛔ 막힘 → 게임 화면 가운데 클릭")
                            self._click(*c, 1)
                        stuck.update(stage=3, t=now)
                        continue
                    if force_kill or (stuck["stage"] == 3 and since > 20):
                        if self._server_lost_check("(2분 막힘)"):
                            self._srv_flag = True
                            return "server_down"
                        if not force_kill:
                            log("⛔ 2분 넘게 막힘 → 게임 끄고 다음 계정")
                        _fr = grab_frame()
                        if _fr is True:
                            return True
                        self._save_stuck(_fr, s.get("memo", "") + "_끄기직전", log_path)
                        c = scr(784, 15)           # 제목줄 X (800x450 창 기준)
                        if c:
                            self._click(*c, 1)
                        q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
                        end_ = time.perf_counter() + 8
                        while q is not None and time.perf_counter() < end_ and not self.stop_flag.is_set():
                            qx, qy, _q = find_on_screen(q, 0.85)
                            if qx is not None:
                                self._wait(0.4)
                                self._click(qx + 88, qy + 80, 1)
                                break
                            time.sleep(0.3)
                        self._wait(5.0)
                        return "stuck_next"
                loop_n += 1
                if loop_n % 50 == 1:
                    log(f"화면 확인 {loop_n}회째 · 1회 {int((time.perf_counter() - now) * 1000)}ms · "
                        f"찾는 범위 {'게임 창만' if roi['box'] else '화면 전체'}")

                def seen(sp):
                    key = (sp["image"], tuple(sp["pos"]) if sp.get("pos") else None, sp.get("radius", 0),
                           sp.get("threshold", 0.8), bool(sp.get("color")), sp.get("tint", ""), bool(sp.get("blue_text")),
                           sp.get("win", ""), tuple(sp.get("area") or ()), sp.get("min_bright", 0),
                           tuple(sp.get("red_area") or ()), tuple(sp.get("scales") or ()),
                           str(sp.get("mask") or ""))
                    if key not in cache:
                        if sp["image"] not in templates:      # 규칙 목록에 없던 그림(같이 보여야 하는 그림 등)
                            templates[sp["image"]] = imread_gray(img_path(sp["image"])) if img_exists(sp["image"]) else None
                        if templates[sp["image"]] is None:
                            cache[key] = None
                            return None
                        cache[key] = self._match(sp, templates[sp["image"]], frame)
                    return cache[key]

                def in_town():
                    # 은기사 마을 글자(미니맵 아래)가 한 번이라도 보였으면 이 단계 동안은 마을로 봄
                    if not town["on"] and time.perf_counter() - town["t"] > 0.8:
                        town["t"] = time.perf_counter()
                        for _n, _sc in (("규_은기사마을위치.png", None), ("규_은기사마을위치2.png", [1.0, 0.985, 1.015, 0.97]),
                                        ("규_은기사마을도착.png", None)):
                            if img_exists(_n):
                                _sp = {"image": _n, "threshold": 0.85, "offset_x": 0, "offset_y": 0}
                                if _sc:
                                    _sp["scales"] = _sc
                                try:
                                    if seen(_sp) is not None:
                                        town["on"] = True
                                        log("🏘 은기사 마을 확인 → AUTO·퀘스트 줄은 안 건드림")
                                        break
                                except Exception:
                                    pass
                    return town["on"]

                def fire_rules(rules_, label):
                    for r in rules_:
                        rid = id(r)
                        _m = r["memo"]
                        if ("AUTO" in _m or "퀘스트 첫 줄" in _m or "스킬 2초" in _m or "새 스킬" in _m) and in_town():
                            continue        # 은기사 마을에서는 AUTO·퀘스트 줄·스킬 규칙 안 씀
                        if stage_of.get(r["memo"]) and stage_cur.get("name") not in stage_of[r["memo"]]:
                            continue        # 진행도: 지금 퀘스트 단계의 규칙이 아님
                        if not self._rule_ok(r, now, used.get(rid, 0), fired_count.get(rid, 0), fired_names):
                            continue
                        if r.get("teleport") and not self._tele_on():
                            continue        # 지저성 마을로 이동 꺼짐
                        if r.get("teleport") and getattr(self, "_tele_here", False):
                            continue        # 이미 지저성 마을에 있음 (지도에서 확인함) → 지도 이동 안 함
                        if r.get("need") and self._tele_on() and not getattr(self, "_tele_here", False) \
                                and seen(r["need"]) is None:
                            continue        # 통장 있는 마을(지저성)에 도착해야 통장 찾기 시작
                        if r.get("pause_need") and not sticky.get("need") and seen(r["pause_need"]) is not None:
                            sticky["need"] = True     # 한 번이라도 보였을 때만 쉬기 적용
                        if r.get("pause_if") and (sticky.get("need") or not r.get("pause_need")) \
                                and time.perf_counter() - start < float(r.get("pause_max", 60)) \
                                and any(seen(x) is not None for x in
                                        (r["pause_if"] if isinstance(r["pause_if"], list) else [r["pause_if"]])):
                            continue        # 먼저 할 일(다이아) 끝날 때까지 잠깐 쉼
                        if r.get("also") and seen(r["also"]) is None:
                            if r.get("also_grace"):
                                # 같이 보여야 하는 그림이 계속 안 보이면 N초 뒤엔 그냥 진행 (그림이 안 맞아서 영영 멈추는 것 방지)
                                # 단, 방금(12초 안) 받는 캐릭터를 직접 눌렀을 때만 — 아니면 엉뚱한 캐릭터가 선택된 것
                                _ab = also_block.setdefault(rid, time.perf_counter())
                                _lc = max([fired_time.get(_n, -1e9) for _n in fired_time if "캐릭터 클릭" in _n] or [-1e9])
                                if time.perf_counter() - _ab < float(r["also_grace"]) \
                                        or time.perf_counter() - _lc > 12:
                                    continue
                            else:
                                continue        # 같이 보여야 하는 그림
                        else:
                            also_block.pop(rid, None)
                        if r.get("before_rule") and r["before_rule"] in fired_names:
                            continue        # 그 규칙이 한 번이라도 됐으면 더 안 함
                        if r.get("lap_only") and not LAPTOP:
                            continue        # 노트북용에서만 쓰는 규칙
                        if r.get("lap_off"):
                            continue        # 노트북에서는 안 쓰는 규칙 (ewfw 글자로 찾는 것)
                        if r.get("pc_only") and LAPTOP:
                            continue        # 데스크탑에서만 쓰는 규칙
                        if r.get("quiet_after") and any(
                                time.perf_counter() - fired_time.get(_qn, -1e9) < float(_qs)
                                for _qn, _qs in r["quiet_after"]):
                            continue        # 그 규칙(예: 그림리퍼 찾아 걷기) 직후 몇 초 동안은 안 함
                        if r.get("idle_after") and \
                                time.perf_counter() - max(fired_time.values(), default=start) < float(r["idle_after"]):
                            continue        # 한동안 아무것도 안 눌렸을 때만 (막힘 풀기)
                        if r.get("shared_cd") and \
                                time.perf_counter() - fired_time.get(r["memo"], -1e9) < float(r.get("cooldown", 0)):
                            continue        # 같은 이름 규칙(그림만 다른 것)끼리 쿨타임 같이 씀
                        if r.get("pause_between"):
                            # 그림 없이 순서로: A(소지품 열기)를 누른 뒤 B(소지품 닫기)를 누르기 전까지는 쉼 (최대 n초)
                            _pa, _pb = r["pause_between"][:2]
                            _pt = float(r["pause_between"][2]) if len(r["pause_between"]) > 2 else 25.0
                            _ta = fired_time.get(_pa, 0)
                            if _ta and _ta > fired_time.get(_pb, 0) and time.perf_counter() - _ta < _pt:
                                continue
                        if r.get("need_count") and \
                                name_cnt.get(r["need_count"][0], 0) < int(r["need_count"][1]):
                            continue    # 그 규칙이 n번 눌린 뒤에만 (예: 30000 다이아 4개 다 쓴 뒤 소지품 닫기)
                        if r.get("skip_count") and \
                                name_cnt.get(r["skip_count"][0], 0) >= int(r["skip_count"][1]):
                            continue    # 그 규칙이 n번 눌렸으면 이제 안 함 (예: 다이아 4개 다 씀)
                        if r.get("after_order"):
                            _oa, _ob = r["after_order"][:2]
                            if _oa not in fired_time or fired_time.get(_ob, 0) <= fired_time.get(_oa, 0):
                                continue    # 순서: _oa 다음에 _ob 가 다시 눌려야 (상자 확인이 아니라 다이아 확인 뒤에 잠금)
                        if r.get("after_gap") and r.get("after_rule") and \
                                time.perf_counter() - fired_time.get(r["after_rule"], 0) < float(r["after_gap"]):
                            continue        # 앞 규칙 직후 잠깐 기다림
                        p = seen(r["when"]) if r["when"] else None
                        if r["when"] and p is None:
                            continue
                        _ul = r["unless"]
                        if (r.get("unless_off_after") and any(n in fired_names for n in r["unless_off_after"])) or \
                                (r.get("unless_off_gap") and r["unless_off_gap"][0] in fired_time and
                                 time.perf_counter() - fired_time[r["unless_off_gap"][0]] > float(r["unless_off_gap"][1])):
                            # 못 올리는 상자를 건너뛰기로 함 → 상자 그림 때문에 막히던 건 무시
                            _ul = [u for u in _ul if not str(u.get("image", "")).startswith("마_Choice")]
                        for _di, _dn, _ds in (r.get("unless_drop") or []):
                            # 거래 물품(주문서 등): 그 물품 규칙을 누르고 n초 지났으면 (못 올리는 물품) 그 그림 때문에 막히지 않음
                            if _dn in fired_time and time.perf_counter() - fired_time[_dn] > float(_ds):
                                _ul = [u for u in _ul if u.get("image") != _di]
                        _blk = next((u for u in _ul if seen(u) is not None), None)
                        if _blk is not None:
                            if r.get("toward") and not _dbg.get(("u", r["memo"], _blk.get("image"))):
                                _dbg[("u", r["memo"], _blk.get("image"))] = 1
                                log(f"… (걷기 안 함: {_blk.get('image')} 보임)")
                            continue
                        if r["use_click_at"] and r["click_at"]:
                            # 직접 찍어 둔 좌표가 있으면 그게 우선
                            if r["target"] and seen(r["target"]) is None and \
                                    r["target"].get("image") != anchor:
                                continue
                            cx, cy = r["click_at"]
                        elif r["target"]:
                            t2 = seen(r["target"])
                            if t2 is None:
                                if r.get("toward") and not _dbg.get(("t", r["memo"])):
                                    _dbg[("t", r["memo"])] = 1
                                    log("… (걷기 안 함: 기준 그림 " + str(r["target"].get("image")) + " 못 찾음)")
                                continue
                            cx, cy = t2[0] + r["target"]["offset_x"], t2[1] + r["target"]["offset_y"]
                            _cir = r.get("circle")
                            if _cir:
                                # 받는 캐릭터가 안 보일 때: 내 캐릭터 둘레를 한 칸씩 빙글빙글 (멀리 안 감)
                                import math as _m
                                _n = max(3, int(_cir.get("n", 8)))
                                _k = fired_count.get(rid, 0) % _n
                                _a = 2 * _m.pi * _k / _n - _m.pi / 2
                                cx = int(cx + float(_cir.get("r", 35)) * _m.cos(_a))
                                cy = int(cy + float(_cir.get("r", 35)) * _m.sin(_a))
                            _tw = r.get("toward")
                            if _tw and roi.get("anchor"):
                                # 목표(예: 받는 캐릭터 자리)가 안 보일 때 → 내 캐릭터(화면 가운데)에서 그쪽으로 한 칸만 걷기
                                _ax, _ay = roi["anchor"]
                                _ccx, _ccy = _ax + _tw["center"][0], _ay + _tw["center"][1]
                                _dx, _dy = cx - _ccx, cy - _ccy
                                _d = (_dx * _dx + _dy * _dy) ** 0.5
                                if _d < float(_tw.get("near", 60)):
                                    if not _dbg.get(("n", r["memo"])):
                                        _dbg[("n", r["memo"])] = 1
                                        log("… (걷기 안 함: 받는 캐릭터 자리가 내 캐릭터 바로 옆)")
                                    continue
                                _st = float(_tw.get("step", 100))
                                _av = _tw.get("avoid")          # 누르면 안 되는 곳(NPC 몸) 근처면 더 멀리 찍음
                                for _k in range(3):
                                    _s = min(_d, _st) / _d
                                    cx, cy = int(_ccx + _dx * _s), int(_ccy + _dy * _s)
                                    if not _av or ((cx - t2[0] - _av[0]) ** 2 + (cy - t2[1] - _av[1]) ** 2) ** 0.5 > _av[2]:
                                        break
                                    _st += 60
                        elif r.get("hold_key"):
                            cx = cy = None
                        elif p is not None:
                            cx, cy = p[0] + r["when"]["offset_x"], p[1] + r["when"]["offset_y"]
                        else:
                            continue
                        if cx is not None and not any(isinstance(r.get(_k), dict) and r[_k].get("win") == "B"
                                                      for _k in ("when", "target")):
                            # 게임 창 밖(바탕화면·작업표시줄·다른 창)은 절대 안 누름 (받는 창 B 규칙은 빼고)
                            try:
                                _gl, _gt = frame[1], frame[2]
                                _gh, _gw = frame[0].shape[:2]
                                if not (_gl <= cx < _gl + _gw and _gt <= cy < _gt + _gh):
                                    if not _dbg.get(("out", r["memo"])):
                                        _dbg[("out", r["memo"])] = 1
                                        log(f"… ({r['memo']}: 누를 자리가 게임 창 밖 ({int(cx)},{int(cy)}) → 안 누름)")
                                    continue
                            except Exception:
                                pass
                        if r.get("auto_off_check") and cx is not None and self._auto_on_sure(cx, cy):
                            continue        # AUTO가 이미 켜져 있음(주황색) → 누르면 꺼지니까 안 누름
                        if cx is not None and roi.get("anchor") and not r.get("allow_arrow"):
                            _ax, _ay = roi["anchor"]
                            _az = lap_info().get("arrow", [112, 140, 100, 126]) if LAPTOP else [112, 140, 100, 126]
                            if _az[0] <= cx - _ax <= _az[1] and _az[2] <= cy - _ay <= _az[3]:
                                continue    # 퀘스트창 접기 화살표(<) 자리는 절대 안 누름
                        if r.get("need_auto_on") and roi.get("anchor"):
                            _ax, _ay = roi["anchor"]
                            _ao = lap_info().get("fixed", {}).get("604,367", [604, 367]) if LAPTOP else [604, 367]
                            if not self._auto_is_on(_ax + _ao[0], _ay + _ao[1]):
                                continue    # AUTO가 꺼져 있으면 스킬 안 누름
                        if r.get("skip_if_auto_on") and roi.get("anchor"):
                            _ax, _ay = roi["anchor"]
                            _ao = lap_info().get("fixed", {}).get("604,367", [604, 367]) if LAPTOP else [604, 367]
                            if self._auto_on_sure(_ax + _ao[0], _ay + _ao[1]):
                                # AUTO 켜져 있음(사냥 중) → 퀘스트 줄 눌러서 이동하면 AUTO가 풀리니까 안 누름
                                # 단, 처치 숫자(퀘스트 줄)가 오래 안 바뀌면(잡을 몬스터가 없음) → 그때는 다시 눌러서 이동
                                if not (r.get("stale_sec") and time.perf_counter() - quest_tr["t"] >= float(r["stale_sec"])):
                                    continue
                                quest_tr["t"] = time.perf_counter()
                        if r.get("auto_on_check") and cx is not None and not self._auto_is_on(cx, cy):
                            continue        # AUTO가 꺼져 있음 → 끌 필요 없음
                        if r.get("blue_px") and p is not None:
                            # 찾은 그림 옆 아이콘이 파란색(켜진 탭)일 때만
                            bx0, by0, bx1, by1, bmin = r["blue_px"]
                            try:
                                with mss.mss() as _sc:
                                    _im = np.array(_sc.grab({"left": int(p[0] + bx0), "top": int(p[1] + by0),
                                                             "width": int(bx1 - bx0), "height": int(by1 - by0)}))
                                _r = _im[..., :3].astype(np.int32)
                                if int(((_r[..., 0] > 150) & (_r[..., 0] - _r[..., 2] > 60)).sum()) < bmin:
                                    continue
                            except Exception:
                                continue
                        if r.get("gold_px_max") and p is not None:
                            # 퀘스트 탭 아이콘이 금색(켜짐)이면 → 이미 퀘스트 탭이라 안 누름
                            gx0, gy0, gx1, gy1, gmax = r["gold_px_max"]
                            try:
                                with mss.mss() as _sc:
                                    _im = np.array(_sc.grab({"left": int(p[0] + gx0), "top": int(p[1] + gy0),
                                                             "width": int(gx1 - gx0), "height": int(gy1 - gy0)}))
                                _r = _im[..., :3].astype(np.int32)
                                B_, G_, R_ = _r[..., 0], _r[..., 1], _r[..., 2]
                                if int(((R_ > 170) & (G_ > 120) & (B_ < 110) & (R_ - B_ > 80)).sum()) > gmax:
                                    continue
                            except Exception:
                                continue
                        # 여러 번 눌러도 진행 안 되면 → 조금 이동 후 다시
                        wp = walk_point(r, rules_) if r.get("max_tries", 0) > 0 else None
                        if wp and tries.get(rid, 0) >= r["max_tries"]:
                            for _ in range(int(r.get("fallback_times", 2))):
                                self._click(int(wp[0]), int(wp[1]), 1)
                                self._wait(0.8)
                            tries[rid] = 0
                            used[rid] = time.perf_counter()
                            return "fired"
                        for k in list(tries):
                            if k != rid:
                                tries[k] = 0
                        tries[rid] = tries.get(rid, 0) + 1
                        if confirm_sec > 0 and not r.get("no_confirm"):
                            # 화면 버벅임 대비: 같은 상황이 잠깐(기본 0.35초) 계속 보일 때만 누름
                            pv = pend.get(rid)
                            if pv is None or pv[1] < loop_n - 1:
                                pend[rid] = (time.perf_counter(), loop_n)
                                continue
                            pend[rid] = (pv[0], loop_n)
                            if time.perf_counter() - pv[0] < confirm_sec:
                                continue
                            pend.pop(rid, None)
                        if r.get("noclick"):
                            cx = cy = None
                        if DIST and cx is not None and str(r.get("memo", "")).startswith("'게임을 종료하시겠습니까?'") \
                                and sys.platform == "win32":
                            # 이 종료창이 이번 계정 창 것이 아니면(통장 창) → 확인 말고 취소
                            _alive = bool(self._my_root())
                            if _alive and self._on_my_window(cx, cy) and \
                                    not any("클라이언트 X" in str(_n) for _n in fired_names):
                                # 끄기 X를 누른 적이 없는데 종료창이 뜸 = 막힘 풀기 ESC 등으로 잘못 뜬 것 → [취소] (캐릭터 안 끄게)
                                self._click(int(cx - 178), int(cy), 1)        # 확인 자리에서 왼쪽 = 취소
                                log("🛡 '게임을 종료하시겠습니까?'가 잘못 뜸(끄기 X 안 눌렀음) → [취소]")
                                used[rid] = time.perf_counter()
                                continue
                            if not _alive or not self._on_my_window(cx, cy):
                                self._fix_recv_exit_dialog(log)
                                if not _alive:
                                    return "finish"
                                used[rid] = time.perf_counter()
                                continue
                        if r.get("pre_delay") and cx is not None:
                            self._wait(float(r["pre_delay"]))      # 화면이 안정될 때까지 잠깐 기다렸다가 누름
                        if cx is not None and r.get("drag"):
                            # 그 자리를 누른 채로 끌기 (목록 내리기)
                            _dx, _dy = r["drag"]
                            self.ms.position = (int(cx), int(cy))
                            self._wait(0.1)
                            self.ms.press(mouse.Button.left)
                            for _k in range(1, 13):
                                self.ms.position = (int(cx + _dx * _k / 12), int(cy + _dy * _k / 12))
                                time.sleep(0.03)
                            self._wait(0.15)
                            self.ms.release(mouse.Button.left)
                        elif cx is not None and r.get("scroll"):
                            # 마우스를 그 자리에 두고 휠 굴리기 (+ 위로 / - 아래로)
                            self.ms.position = (int(cx), int(cy))
                            self._wait(0.15)
                            for _ in range(abs(int(r["scroll"]))):
                                self.ms.scroll(0, 1 if r["scroll"] > 0 else -1)
                                self._wait(0.05)
                        elif cx is not None and r.get("click_gap") and r["clicks"] > 1:
                            for _k in range(r["clicks"]):          # 한 번씩 간격 두고 (선택 → 사용)
                                self._click(int(cx), int(cy), 1)
                                self._wait(float(r["click_gap"]))
                        elif cx is not None:
                            _tg = r.get("target") or {}
                            if DIST and _tg.get("image") == "규_기준_타이틀.png" \
                                    and int(_tg.get("offset_x", 0)) >= (480 if SMALL else 700):
                                # 끄기 X: 이번 계정 창 제목줄에서 X 그림을 직접 찾아서 누름 (옆의 ㅁ(최대화)를 잘못 누르지 않게)
                                _px = self._find_close_x()
                                if _px:
                                    cx, cy = _px
                            if sys.platform == "win32" and _tg.get("image") == "규_기준_타이틀.png" \
                                    and int(_tg.get("offset_x", 0)) >= (480 if SMALL else 700):
                                # 이번 계정 창이 이미 닫혔으면 → 끄기 X 누를 필요 없음, 이 계정 끝 (통장 창 X로 가지 않게)
                                _nh0 = getattr(self, "_new_client_hwnd", None) or getattr(self, "_client_hwnd", None)
                                try:
                                    import ctypes
                                    _alive = bool(_nh0) and bool(ctypes.windll.user32.IsWindow(_nh0))
                                except Exception:
                                    _alive = True
                                if _nh0 and not _alive:
                                    log("이번 계정 게임 창이 이미 닫힘 → 끄기 X 안 누르고 이 계정 끝 (통장 창은 안 건드림)")
                                    return "finish"
                            if sys.platform == "win32" and _tg.get("image") == "규_기준_타이틀.png" \
                                    and int(_tg.get("offset_x", 0)) >= (480 if SMALL else 700) and \
                                    not self._x_on_my_window(cx, cy):
                                # 게임 끄기 X 를 누르려는데 그 자리가 통장 창 → 절대 안 누름
                                if not _dbg.get(("recvX", r["memo"])):
                                    _dbg[("recvX", r["memo"])] = 1
                                    log(f"🛡 '{r['memo']}' — 누를 X가 이번 계정 창이 아님(통장 등) → 안 누름")
                                continue
                            if DIST and SMALL and not (_tg.get("image") == "규_기준_타이틀.png"
                                                       and int(_tg.get("offset_x", 0)) >= 480):
                                _o = self._client_org()
                                if _o and _o[0] - 12 <= cx <= _o[0] + 720 and _o[1] - 40 <= cy <= _o[1] + 372 and (
                                        cy < _o[1] + 1 or cx > _o[0] + 641):
                                    # 게임 화면 밖(제목줄 X·ㅁ·_ / 오른쪽 도구줄) → 절대 안 누름 (게임 꺼짐 방지)
                                    if not _dbg.get(("bar", r["memo"])):
                                        _dbg[("bar", r["memo"])] = 1
                                        log(f"🛡 '{r['memo']}' — 누를 자리가 게임 화면 밖(제목줄·도구줄) → 안 누름")
                                    used[rid] = time.perf_counter()
                                    continue
                            self._click(int(cx), int(cy), r["clicks"])
                        if r.get("hold_key") and self._keys_ok():
                            keys = parse_key_combo(r["hold_key"])
                            for k in keys:
                                self.kb.press(k)
                            self._wait(float(r.get("hold_sec", 1.0)))
                            for k in reversed(keys):
                                self.kb.release(k)
                        used[rid] = time.perf_counter()
                        self._last_fire_t = time.time()
                        if r.get("tele_here"):
                            self._tele_here = True      # 지도에 '지저성 마을'이 떠 있음 = 이미 여기 → 이동 안 함
                        fired_count[rid] = fired_count.get(rid, 0) + 1
                        fired_names.add(r["memo"])
                        name_cnt[r["memo"]] = name_cnt.get(r["memo"], 0) + 1
                        for _mk in r.get("marks", []) or []:
                            fired_names.add(_mk)          # 이 규칙이 실행되면 다른 규칙도 '실행됨'으로 침
                        if "출석 보상 창" in r["memo"]:
                            _acc = getattr(self, "last_acc", None) or {}
                            if _acc and not _acc.get("_attended"):
                                _acc["_attended"] = True
                                acc_update(_acc.get("id", ""), attend=True)     # accounts.csv 오늘 칸 → Y
                        fired_time[r["memo"]] = time.perf_counter()
                        recent_fires.append((fired_time[r["memo"]], r["memo"]))
                        self._auto_shot(frame[3].get("raw"), r["memo"])     # 누르기 직전 화면 자동 저장
                        status(f"▶ {label}: {r['memo']}  ({min(ptr + 1, len(items))}/{len(items)})  (F8 정지)")
                        _memo_show = r['memo']
                        if DIST:
                            _memo_show = _memo_show.replace("Pplhmlze", "통장").replace("Pp 쪽", "통장 쪽").replace("ewfw", "통장")
                        elif LAPTOP and lap_info().get("recv", {}).get("name"):
                            _memo_show = _memo_show.replace("ewfw", lap_info()["recv"]["name"])   # 노트북: 받는 캐릭터 이름으로 보이게
                        log(f"▶ {_memo_show}  클릭 ({cx}, {cy})")
                        if DIST and cx is not None and r["memo"] in _TRADE_FAST:
                            # 잠금·거래 버튼 자리 기억 (A창은 게임 창 기준, 받는 창(B)은 화면 그대로)
                            self._trade_pos_load()
                            if r.get("win") == "B" or (r.get("target") or r.get("when") or {}).get("win") == "B":
                                self._trade_pos[r["memo"]] = ("B", int(cx), int(cy))
                            else:
                                self._trade_pos[r["memo"]] = ("A", int(cx) - frame[1], int(cy) - frame[2])
                            try:      # 다시 켜도(업데이트 후에도) 첫 계정부터 빠르게 → 파일에 저장
                                with open(os.path.join(BASE_DIR, "거래버튼자리.json"), "w", encoding="utf-8") as _f:
                                    json.dump({k_: list(v_) for k_, v_ in self._trade_pos.items()}, _f, ensure_ascii=False)
                            except Exception:
                                pass
                        if DIST and r["memo"] == "거래창: A 잠금" and self._trade_pos_load() and \
                                all(k in self._trade_pos for k in _TRADE_FAST[1:]):
                            # ⚡ A 잠금 누르자마자: 받는 창 잠금 광클 → A 거래 → 받는 창 거래 광클 (기억한 자리, 화면 확인 안 기다림)
                            #   누른 버튼은 비활성화되니 여러 번 눌러도 다음 단계에 영향 없음
                            def _tp(k):
                                v = self._trade_pos[k]
                                return (v[1] + frame[1], v[2] + frame[2]) if v[0] == "A" else (v[1], v[2])
                            log("⚡ 잠금 → 잠금 → 거래 → 거래 빠르게 (버튼이 어두워지면=비활성 바로 다음)")

                            def _lum(pt):
                                # 버튼 자리 밝기 (켜진 버튼 = 밝음, 누르고 비활성 = 어두움)
                                try:
                                    with mss.mss() as _sc:
                                        _a = np.array(_sc.grab({"left": int(pt[0]) - 14, "top": int(pt[1]) - 6,
                                                                "width": 28, "height": 12}))
                                    return float(_a[..., :3].mean())
                                except Exception:
                                    return None

                            def _burst(k, need_bright):
                                pt = _tp(k)
                                b0 = _lum(pt)
                                if need_bright and b0 is not None:
                                    # 아직 비활성(어두움)이면 켜질 때까지 짧게 기다림 (최대 2초)
                                    end_ = time.perf_counter() + 2.0
                                    while time.perf_counter() < end_ and not self.stop_flag.is_set():
                                        bb = _lum(pt)
                                        if bb is not None and bb > b0 * 1.12:
                                            b0 = bb
                                            break
                                        time.sleep(0.04)
                                for _ in range(10):          # 광클: 어두워지면(비활성) 바로 멈춤
                                    if self.stop_flag.is_set():
                                        break
                                    self._click(*pt, 1)
                                    time.sleep(0.04)
                                    bb = _lum(pt)
                                    if b0 is not None and bb is not None and bb < b0 * 0.88:
                                        break
                                fired_names.add(k)
                                fired_time[k] = time.perf_counter()

                            _burst("받는 창(B): 잠금", False)     # 받는 창 잠금: 바로 광클 (어두워지면 멈춤)
                            # 거래 버튼은 누를 때 반짝이는 효과 때문에 밝기로 못 읽음 → 고정 자리를 그냥 번갈아 광클
                            # (비활성일 때 눌러도 아무 일 없음) A 거래 → 받는 창 거래 × 4바퀴
                            _pa, _pb = _tp("거래창: A 거래"), _tp("받는 창(B): 거래")
                            for _ in range(3):           # 창 바꿀 때마다 시간이 걸리니 같은 창은 두 번씩 몰아서
                                if self.stop_flag.is_set():
                                    break
                                self._click(*_pa, 2)
                                self._click(*_pb, 2)
                            for _k in ("거래창: A 거래", "받는 창(B): 거래"):
                                fired_names.add(_k)
                                fired_time[_k] = time.perf_counter()
                        if r.get("finish"):
                            return "finish"
                        # 배포판 거래 단계(수락·다이아·MAX·확인·잠금·거래)는 클릭 뒤 기다림을 짧게
                        _fast = DIST and str(r.get("memo", "")).startswith(
                            ("거래창:", "숫자판:", "상자 숫자판:", "받는 창(B)", "'개인 거래가", "'게임을 종료"))
                        self._wait(min(after, 0.08) if _fast else after)
                        return "fired"
                    return None

                if roi.get("anchor") and not in_town():
                    try:
                        _ax, _ay = roi["anchor"]
                        _ao = lap_info().get("fixed", {}).get("604,367", [604, 367]) if LAPTOP else [604, 367]
                        self._auto_track((_ax + _ao[0], _ay + _ao[1]))
                    except Exception:
                        pass
                # ① 규칙: 보이면 바로 (튜토리얼 안내, 팝업, 스탯창, 대화 끝내기 …)
                # 퀘스트 첫 줄(처치 숫자) 변화 감시: 바뀌면 시간 갱신
                try:
                    _so = frame[3].get("scene_org")
                    if _so is not None:
                        _g = frame[0][max(0, _so[1] + 158):max(0, _so[1] + 182), max(0, _so[0] + 5):max(0, _so[0] + 180)]
                        _sig = (_g > 170) if _g.size else None      # 흰 글자만 (뒤 배경 움직임은 무시)
                        if _sig is not None:
                            if quest_tr.get("sig") is None or quest_tr["sig"].shape != _sig.shape or \
                                    float((_sig != quest_tr["sig"]).mean()) > 0.01:
                                quest_tr["t"] = time.perf_counter()
                            quest_tr["sig"] = _sig
                except Exception:
                    pass
                if stages:
                    # 진행도: 왼쪽 퀘스트창의 표시로 지금 단계를 정함 (안 보이면 직전 단계 유지)
                    hit = None
                    for sg in stages:
                        if any(seen(m) is not None for m in sg.get("markers", [])):
                            hit = sg
                            break
                    if hit is None and s.get("stage_default") and stage_cur.get("name") != s["stage_default"]["name"] \
                            and seen(s["stage_default"]["marker"]) is not None:
                        hit = s["stage_default"]       # 퀘스트창은 보이는데 아는 퀘스트가 아님 → 기타
                    if hit is not None and hit["name"] != stage_cur.get("name"):
                        stage_cur["name"] = hit["name"]
                        stage_cur["no"] = stages.index(hit) + 1 if hit in stages else 0
                        _tot = len([x for x in stages if x.get("markers")])
                        _no = f"{stage_cur['no']}/{_tot}" if stage_cur["no"] else "-"
                        log(f"📍 진행도 {_no}: {hit['name']}")
                        self._save_progress(s.get("memo", ""), _no, hit["name"])
                        status(f"📍 진행도 {_no}: {hit['name']}")
                        try:
                            _si = self.steps.index(s)
                            self._stage_mark = (_si, hit["name"])
                            self.ui(lambda _i=_si: self.refresh_list(current=_i, keep_sel=False))
                        except Exception:
                            pass
                res = fire_rules(always_rules, "규칙") if always_rules else None
                if res == "finish":
                    return True
                if res:
                    last_progress = last_real = time.perf_counter()
                    continue

                if ptr < len(items):
                    it = items[ptr]
                    if it["type"] not in IMAGE_STEPS:
                        if it["type"] == "type_text":
                            self.kb.type(it.get("text", ""))
                        elif it["type"] == "key":
                            self._tap(*parse_key_combo(it["key"]))
                        elif it["type"] == "click_pos" and not pos_missing(it):
                            self._click(int(it["x"]), int(it["y"]), it.get("clicks", 1))
                        elif it["type"] == "sleep":
                            self._wait(it.get("seconds", 1))
                        ptr += 1
                        last_progress = time.perf_counter()
                        continue

                    def look(x):
                        sp = {"pos": None, "radius": 0, "threshold": x.get("threshold", 0.85)}
                        if x.get("pos"):
                            ox, oy = x.get("offset_x", 0), x.get("offset_y", 0)
                            sp["pos"] = [x["pos"][0] - ox, x["pos"][1] - oy]
                            sp["radius"] = x.get("radius", 120) or 0
                        return self._match(sp, templates[x["image"]], frame)

                    # ② 녹화 동작: 앞으로 window개 중 보이는 것
                    hit = None
                    for j in range(ptr, min(len(items), ptr + window)):
                        if items[j]["type"] not in IMAGE_STEPS:
                            break
                        if j > ptr and j in repeat:
                            continue
                        p = look(items[j])
                        if p is not None:
                            hit = (j, p)
                            break
                    if hit:
                        j, p = hit
                        x = items[j]
                        self._click(p[0] + x.get("offset_x", 0), p[1] + x.get("offset_y", 0), x.get("clicks", 1))
                        ptr = j + 1
                        last_progress = last_real = time.perf_counter()
                        status(f"▶ 스마트 재생 {ptr}/{len(items)}  (F8 정지)")
                        self._wait(after)
                        continue
                    # ③ 반복 동작
                    fired = False
                    for k in common:
                        if now - common_used.get(k, 0) < 1.5:
                            continue
                        x = items[k]
                        p = look(x)
                        if p is not None:
                            self._click(p[0] + x.get("offset_x", 0), p[1] + x.get("offset_y", 0),
                                        x.get("clicks", 1))
                            common_used[k] = now
                            fired = True
                            self._wait(after)
                            break
                    if fired:
                        continue
                # ④ 도움 규칙 (한동안 진행 없을 때)
                if assist_rules and now - last_progress > assist_after:
                    res = fire_rules(assist_rules, "도움")
                    if res == "finish":
                        return True
                    if res:
                        continue
                # ⑤ 녹화 위치 그대로 클릭하고 넘어감 (걷기 등)
                if ptr < len(items):
                    it = items[ptr]
                    waited = now - last_progress
                    limit = max(fmin, float(it.get("gap", 2.0)) * factor) if factor > 0 else None
                    if ptr in repeat and waited > max(fmin, float(it.get("gap", 2.0)) * max(factor, 1.0)):
                        ptr += 1
                        last_progress = time.perf_counter()
                        continue
                    if limit is not None and waited > limit and it.get("pos"):
                        self._click(int(it["pos"][0]), int(it["pos"][1]), it.get("clicks", 1))
                        status(f"▶ 스마트 재생 {ptr + 1}/{len(items)} · 녹화 위치 클릭  (F8 정지)")
                        ptr += 1
                        last_progress = last_real = time.perf_counter()
                        self._wait(after)
                        continue
                elif not always_rules and not assist_rules:
                    return True          # 녹화 끝 + 규칙 없음 → 끝
                if idle > 0 and now - last_real > idle:
                    return f"스마트 재생: {int(idle)}초 동안 진행이 없어 멈춤"
                if now - last_real > 20:
                    el = int(now - last_real)
                    status(f"⏳ {el}초째 맞는 규칙 없음 — 계속 확인 중  ({min(ptr + 1, len(items))}/{len(items)})"
                           "  (F8 정지)")
                time.sleep(0.15)
            return True
        finally:
            sct.close()

    # ================= 장면 모으기 =================
    @staticmethod
    def _region_file():
        return os.path.join(BASE_DIR, "게임화면영역.txt")

    def _load_region(self):
        try:
            with open(self._region_file(), encoding="utf-8") as f:
                v = [int(x) for x in f.read().split()]
            return tuple(v[:4]) if len(v) >= 4 else None
        except Exception:
            return None

    def select_scene_region(self):
        """멈춘 화면 위에서 게임 화면(1280x720 부분)을 드래그해서 지정"""
        if self.running:
            return
        self.root.withdraw()
        self.root.after(350, self._region_overlay)

    def _region_overlay(self):
        import base64
        with mss.mss() as sct:
            mon = sct.monitors[0]
            shot = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
        top.attributes("-topmost", True)
        cv = tk.Canvas(top, cursor="cross", highlightthickness=0, bg="black")
        cv.pack(fill="both", expand=True)
        ok, buf = cv2.imencode(".png", shot)
        photo = tk.PhotoImage(data=base64.b64encode(buf.tobytes()))
        top._photo = photo
        cv.create_image(0, 0, image=photo, anchor="nw")
        cv.create_rectangle(0, 0, mon["width"], 70, fill="black", stipple="gray50", outline="")
        cv.create_text(mon["width"] // 2, 35, text="게임 화면 부분(1280x720)을 드래그하세요  (취소: ESC)",
                       fill="white", font=("맑은 고딕", 18, "bold"))
        size_txt = cv.create_text(mon["width"] // 2, 90, text="", fill="yellow", font=("맑은 고딕", 14, "bold"))
        st = {"x": 0, "y": 0, "rect": None}

        def press(e):
            st["x"], st["y"] = e.x, e.y
            st["rect"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2)

        def drag(e):
            if st["rect"]:
                cv.coords(st["rect"], st["x"], st["y"], e.x, e.y)
                cv.itemconfigure(size_txt, text=f"{abs(e.x - st['x'])} x {abs(e.y - st['y'])}")

        def release(e):
            x1, x2 = sorted((st["x"], e.x))
            y1, y2 = sorted((st["y"], e.y))
            top.destroy()
            self.root.deiconify()
            if x2 - x1 < 50 or y2 - y1 < 50:
                self.set_status("영역 지정 취소", "#dfe6e9")
                return
            self.scene_region = (mon["left"] + x1, mon["top"] + y1, x2 - x1, y2 - y1)
            with open(self._region_file(), "w", encoding="utf-8") as f:
                f.write(" ".join(str(v) for v in self.scene_region))
            self.set_status(f"게임 화면 영역 저장: {x2 - x1} x {y2 - y1} (위치 {self.scene_region[0]}, "
                            f"{self.scene_region[1]})", "#55efc4")

        def cancel(_=None):
            top.destroy()
            self.root.deiconify()
        cv.bind("<ButtonPress-1>", press)
        cv.bind("<B1-Motion>", drag)
        cv.bind("<ButtonRelease-1>", release)
        top.bind("<Escape>", cancel)
        top.focus_force()

    def toggle_collect(self):
        if not self.collecting and not self.scene_region:
            if not messagebox.askyesno("게임 화면 영역", "아직 게임 화면 영역을 지정하지 않았습니다.\n"
                                                    "지금 지정할까요? (아니오 = 화면 전체 저장)"):
                pass
            else:
                self.select_scene_region()
                return
        self.collecting = not self.collecting
        if self.collecting:
            os.makedirs(SCENE_DIR, exist_ok=True)
            n = self._next_scene_no() - 1
            self.set_status(f"📸 장면 모으기 켜짐 — 게임에서 F6 누를 때마다 저장 (지금 {n}장)", "#a29bfe")
        else:
            self.set_status(f"📸 장면 모으기 꺼짐 — {self._next_scene_no() - 1}장 저장됨", "#dfe6e9")

    def _next_scene_no(self):
        nums = [int(os.path.splitext(f)[0]) for f in os.listdir(SCENE_DIR)
                if f.lower().endswith(".png") and os.path.splitext(f)[0].isdigit()] if os.path.isdir(SCENE_DIR) else []
        return max(nums, default=0) + 1

    def _save_scene(self):
        try:
            os.makedirs(SCENE_DIR, exist_ok=True)
            with mss.mss() as sct:
                if self.scene_region:
                    l, t, w, h = self.scene_region
                    mon = {"left": l, "top": t, "width": w, "height": h}   # 게임 화면만
                else:
                    mon = sct.monitors[0]
                shot = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
            n = self._next_scene_no()
            imwrite(os.path.join(SCENE_DIR, f"{n}.png"), shot)
            # 이 사진의 왼쪽 위가 실제 화면에서 어디인지 기록 (좌표 계산용)
            with open(os.path.join(SCENE_DIR, "화면정보.txt"), "w", encoding="utf-8") as f:
                f.write(f"left={mon['left']} top={mon['top']} width={mon['width']} height={mon['height']}\n")
            if sys.platform == "win32":
                try:
                    import winsound
                    winsound.MessageBeep()
                except Exception:
                    pass
            self.ui(lambda n=n: self.set_status(f"📸 {n}.png 저장 — 계속 F6 (끄려면 버튼 다시)", "#a29bfe"))
        except Exception as e:
            self.ui(lambda e=e: self.set_status(f"저장 실패: {e}", "#fab1a0"))

    def open_scene_dir(self):
        os.makedirs(SCENE_DIR, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(SCENE_DIR)

    # ================= 따라하기 녹화 =================
    def toggle_teach(self):
        if self.running:
            return
        if self.teaching:
            self.teaching = False
            self.set_status(f"녹화 끝: {self.teach_added}개 단계 등록", "#55efc4")
            a, b = self.teach_start, self.teach_insert
            tgt = getattr(self, "teach_target", None)
            self.teach_target = None
            if tgt is not None and tgt in self.steps and b > a:
                # 선택해 둔 스마트 재생 단계 안에 채워 넣기 (도움 규칙 등 설정은 유지)
                pos = self.steps.index(tgt)
                tmp_memo = tgt.get("memo")
                self.wrap_smart(a, b, memo=tmp_memo)
                new = self.steps[a]
                tgt["items"] = tgt.get("items", []) + new["items"]
                del self.steps[a]
                if "녹화 필요" in (tgt.get("memo") or ""):
                    tgt["memo"] = f"스마트 재생 — {time.strftime('%m/%d %H:%M')} 녹화"
                self.refresh_list(keep_sel=False)
                self._select([pos])
                self.set_status(f"녹화 끝: {pos + 1}번 스마트 재생에 {b - a}개 동작을 채웠습니다. [저장]하세요",
                                "#55efc4")
                return
            if b - a >= 2 and messagebox.askyesno(
                    "스마트 재생으로 묶기",
                    f"방금 녹화한 {b - a}개 동작을 '스마트 재생' 하나로 묶을까요? (추천)\n\n"
                    "· 다음에 누를 걸 화면에서 찾아서 누르고, 순서가 좀 달라져도 따라갑니다\n"
                    "· 대화 끝내기처럼 여러 번 누른 건 보일 때마다 알아서 누릅니다\n"
                    "· 그림으로 못 찾는 건(걷기 등) 녹화 때 시간만큼 기다렸다가 그 위치를 누릅니다"):
                self.wrap_smart(a, b, memo=f"스마트 재생 — {time.strftime('%m/%d %H:%M')} 녹화")
            return
        idx = self.selected_index()
        self.teach_insert = len(self.steps) if idx is None else idx + 1
        self.teach_start = self.teach_insert
        self.teach_target = None
        if idx is not None and self.steps[idx]["type"] == "smart":
            self.teach_target = self.steps[idx]
            if self.steps[idx].get("items") and not messagebox.askyesno(
                    "이어서 녹화", "이 스마트 재생 뒤에 이어서 녹화할까요?\n(아니오 = 녹화 취소)"):
                return
        self.teach_added = 0
        self.teaching = True
        self.set_status(f"🎥 녹화 중 — 게임을 진행하세요. {self.teach_insert + 1}번부터 쌓입니다 (F7 끝)", "#ff7675")

    def _on_teach_click(self, x, y, button, pressed):
        if not self.teaching or not pressed or button != mouse.Button.left:
            return
        wx, wy, ww, wh = self.win_rect
        if wx <= x <= wx + ww and wy <= y <= wy + wh:
            return   # 이 프로그램 창 클릭은 무시
        # 클릭한 '그 순간' 화면을 찍어둠 (처리는 별도 스레드에서)
        sct = getattr(self._tl, "sct", None)
        if sct is None:
            sct = self._tl.sct = mss.mss()
        mon = sct.monitors[0]
        shot = np.array(sct.grab(mon))
        self.teach_q.put(("click", x, y, time.time(), shot, mon["left"], mon["top"]))

    @staticmethod
    def _unique_patch(shot, px, py):
        """클릭 지점 주변을 잘라내되, 화면에 비슷한 곳이 또 있으면 점점 크게 자름"""
        gray = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
        H, W = gray.shape
        best = None
        for w, h in ((110, 50), (180, 80), (280, 130), (400, 180)):
            w, h = min(w, W), min(h, H)
            x1 = min(max(px - w // 2, 0), W - w)
            y1 = min(max(py - h // 2, 0), H - h)
            tpl = gray[y1:y1 + h, x1:x1 + w]
            if tpl.std() < 3:   # 단색 영역은 판별 불가 → 더 크게
                continue
            res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
            ry1, ry2 = max(y1 - h // 2, 0), y1 + h // 2 + 1
            rx1, rx2 = max(x1 - w // 2, 0), x1 + w // 2 + 1
            res[ry1:ry2, rx1:rx2] = -1   # 자기 자신 위치 제외
            second = float(res.max()) if res.size else -1
            best = (x1, y1, w, h, second < 0.9)
            if second < 0.9:
                break
        if best is None:
            w, h = min(180, W), min(80, H)
            best = (min(max(px - w // 2, 0), W - w), min(max(py - h // 2, 0), H - h), w, h, False)
        x1, y1, w, h, unique = best
        crop = cv2.cvtColor(shot[y1:y1 + h, x1:x1 + w], cv2.COLOR_BGRA2BGR)
        return crop, px - (x1 + w // 2), py - (y1 + h // 2), unique

    def _teach_worker(self):
        last_click = None
        n = 0
        while True:
            item = self.teach_q.get()
            try:
                if item[0] == "click":
                    _, x, y, t, shot, left, top = item
                    # 더블클릭이면 앞 단계를 더블클릭으로 바꿈
                    if last_click and t - last_click[0] < 0.4 and abs(x - last_click[1]) < 6 \
                            and abs(y - last_click[2]) < 6:
                        self.ui(lambda st=last_click[3]: (st.__setitem__("clicks", 2), self.refresh_list()))
                        last_click = None
                        continue
                    crop, ox, oy, unique = self._unique_patch(shot, x - left, y - top)
                    n += 1
                    while True:
                        fname = time.strftime("퀘_%m%d_%H%M%S") + f"_{n:03d}.png"
                        if not img_exists((fname)):
                            break
                        n += 1
                    imwrite(img_path(fname), crop)
                    step = img(f"자동{'' if unique else ' ⚠ 비슷한 곳 있음'}", fname, timeout=30)
                    step["offset_x"], step["offset_y"] = int(ox), int(oy)
                    step["pos"] = [int(x), int(y)]          # 녹화 때 실제 클릭 좌표 (크로스체크용)
                    step["radius"] = 120
                    step["fallback"] = True
                    step["t"] = t
                    last_click = (t, x, y, step)
                    self.ui(lambda st=step: self._insert_taught(st))
                else:
                    key = item[1]
                    last_click = None
                    if isinstance(key, keyboard.Key):
                        if key.name.split("_")[0] in ("ctrl", "alt", "shift", "cmd"):
                            continue
                        self.ui(lambda k=key.name: self._insert_taught({"type": "key", "key": k, "memo": "자동"}))
                    elif getattr(key, "char", None) and key.char.isprintable():
                        self.ui(lambda c=key.char: self._insert_taught_char(c))
            except Exception as e:
                self.ui(lambda e=e: self.set_status(f"녹화 처리 오류: {e}", "#fab1a0"))

    def _insert_taught(self, step):
        pos = min(self.teach_insert, len(self.steps))
        self.steps.insert(pos, step)
        self.teach_insert = pos + 1
        self.teach_added += 1
        self.refresh_list(keep_sel=False)
        self.tree.see(str(pos))
        self.set_status(f"🎥 녹화 중 — {self.teach_added}개 등록 (F7 끝)", "#ff7675")

    def _insert_taught_char(self, ch):
        pos = min(self.teach_insert, len(self.steps))
        prev = self.steps[pos - 1] if pos > 0 else None
        if prev and prev["type"] == "type_text" and prev.get("memo") == "자동":
            prev["text"] += ch
            self.refresh_list(keep_sel=False)
        else:
            self._insert_taught({"type": "type_text", "text": ch, "memo": "자동"})

    def _last_csv_account(self):
        try:
            with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
                rows = list(csv.reader(f))
            if len(rows) >= 2 and len(rows[-1]) >= 4:
                return {"id": rows[-1][1], "pw": rows[-1][2], "name": rows[-1][3]}
        except Exception:
            pass
        return None

    def start_from_selected(self):
        if self.running:
            return
        idx = self.selected_index()
        if idx is None:
            messagebox.showinfo("알림", "시작할 단계를 목록에서 선택하세요.")
            return
        if idx == 0:
            self.start()
            return
        acc = self.last_acc or self._last_csv_account()
        if acc:
            ans = messagebox.askyesnocancel(
                "어떤 계정으로?",
                f"{idx + 1}단계부터 시작합니다.\n\n"
                f"직전 계정으로 이어서 할까요?\n"
                f"  아이디: {acc['id']}\n  비밀번호: {acc['pw']}\n  캐릭터명: {acc['name']}\n\n"
                "예 = 이 계정으로 이어서 / 아니오 = 새 랜덤 계정")
            if ans is None:
                return
            if not ans:
                acc = None
        self.start(from_index=idx, resume_acc=dict(acc) if acc else None)

    def start(self, from_index=0, resume_acc=None):
        if self.running:
            return
        if DIST and sys.platform == "win32" and not getattr(self, "_dpi_ok_asked", False):
            try:
                _bad = []
                import ctypes.wintypes as _wt

                @ctypes.WINFUNCTYPE(_wt.BOOL, _wt.HANDLE, _wt.HDC, ctypes.POINTER(_wt.RECT), _wt.LPARAM)
                def _mcb(hm, _hdc, _rc, _l):
                    _dx, _dy = ctypes.c_uint(), ctypes.c_uint()
                    ctypes.windll.shcore.GetDpiForMonitor(hm, 0, ctypes.byref(_dx), ctypes.byref(_dy))
                    if _dx.value and _dx.value != 96:
                        _bad.append(round(_dx.value / 96 * 100))
                    return True
                ctypes.windll.user32.EnumDisplayMonitors(None, None, _mcb, 0)
                if _bad:
                    self._dpi_ok_asked = True
                    if not messagebox.askyesno("화면 배율", f"화면 배율이 100%가 아닌 모니터가 있어요 ({', '.join(str(b) + '%' for b in _bad)}).\n"
                                               "게임 창이 그 모니터에 있으면 그림을 못 찾습니다.\n\n"
                                               "바탕화면 오른쪽 클릭 → 디스플레이 설정 → 배율 100%\n"
                                               "(모니터가 여러 개면 게임 띄울 모니터를 100%로)\n\n그래도 실행할까요?", parent=self.root):
                        return
            except Exception:
                pass
        if DIST:
            _sz = self._detect_ui_by_recv()
            if _sz:
                _pm = "노트북용" if _sz == "큼" else "데스크탑용"
                if _sz != ui_size_saved():
                    try:
                        with open(os.path.join(BASE_DIR, "화면크기.txt"), "w", encoding="utf-8") as f:
                            f.write(_sz)
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"🖥 게임 글자 크기: {_sz} → "
                                    + ("큰 화면용 그림 사용\n" if _sz == "큼" else "보통 그림 사용\n"))
                    except Exception:
                        pass
                self.pc_mode.set(_pm)
                self._pc_mode = _pm
            ok, why, _ent = perm_info()
            if not ok:
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + f"⛔ 사용 불가: {why}\n")
                except Exception:
                    pass
                self.set_status(f"⛔ {why}", "#fab1a0")
                messagebox.showwarning("사용 불가", f"{why}\n\nPC번호: {pc_id()}", parent=self.root)
                return
        if not getattr(self, "_chain_starting", False):
            self._chain_mode = ""          # 손으로 시작 → 자동 넘어가기 기록 지움
        self._chain_starting = False
        if not DIST and last_no_day() != game_day_start() and acc_renumber_by_access():
            # 새 날(05시 지남) 처음 실행 → 오래 접속 안 한 순으로 순번 다시 매기고 1번부터
            self.start_no_var.set("1")
            self._refresh_last_no()
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + "🔢 새 날 → 순번 다시 매김 (가장 오래 접속 안 한 캐릭터가 1번)\n")
            except Exception:
                pass
        try:
            self._start_no = max(0, int(str(self.start_no_var.get()).strip()))
        except Exception:
            self._start_no = 0
        if self.teaching:
            messagebox.showinfo("알림", "따라하기 녹화 중입니다. F7로 먼저 끝내세요.")
            return
        if not self.steps:
            messagebox.showinfo("알림", "단계가 없습니다. [기본 시나리오 만들기]를 누르세요.")
            return
        rule_skip = []
        missing = [f"{i + 1}. {s.get('memo') or s.get('image')}" for i, s in enumerate(self.steps)
                   if (s["type"] not in ("watch", "smart") and any(req and not img_exists((f)) for _, f, req in step_images(s)))
                   or (s["type"] == "smart" and any(not img_exists(it.get("image", "")) for it in s.get("items", [])
                                                    if it["type"] in IMAGE_STEPS))
                   or pos_missing(s)
                   or smart_needs_rec(s)
                   or (s["type"] == "watch" and s.get("end_image") and not img_exists(s["end_image"]))]
        for i, st in enumerate(self.steps):
            if st["type"] in ("watch", "smart"):
                rs = st.get("rules", []) if st["type"] == "watch" else \
                    [r for x in smart_rule_sets(st) for r in x]
                skipped = [r.get("memo") for r in rs if rule_missing(r)]
                if skipped:
                    rule_skip.append(f"{i + 1}단계: " + ", ".join(skipped))
        if missing:
            messagebox.showwarning("이미지 없음", "아래 단계의 이미지를 먼저 지정하세요:\n\n" + "\n".join(missing))
            return
        if rule_skip:
            # 그림 없는 규칙은 막지 않고 건너뜀 (알려만 줌)
            self.set_status("그림 없는 규칙은 건너뜀: " + " / ".join(rule_skip)[:120], "#ffeaa7")
        for i, s in enumerate(self.steps):
            if s["type"] == "check_error" and self._find_step_by_image(s.get("goto_image", "")) is None:
                messagebox.showwarning("설정 오류", f"{i + 1}단계: 실패 시 돌아갈 단계를 찾을 수 없습니다.\n"
                                                  "더블클릭해서 '돌아갈 단계 번호'를 지정하세요.")
                return
        try:
            prefix = self.id_prefix.get().strip()
            cfg = {
                "repeat": int(self.repeat.get()),
                "step_gap": float(self.step_gap.get()),
                "loop_gap": float(self.loop_gap.get()),
                "prefix": prefix,
                "id_len": int(self.id_len.get()),
                "pw_len": int(self.pw_len.get()),
                "name_len": int(self.name_len.get()),
                "game_keys": self.type_mode.get().startswith("게임"),
                "keep_going": bool(self.keep_going.get()),
                "acc_source": getattr(self, "acc_source", "random"),
            }
        except (tk.TclError, ValueError):
            messagebox.showerror("오류", "실행 설정 숫자를 확인하세요.")
            return
        err = None
        if not 3 <= cfg["id_len"] <= 8:
            err = "아이디 길이는 3~8"
        elif not 8 <= cfg["pw_len"] <= 32:
            err = "비밀번호 길이는 8~32"
        elif not 2 <= cfg["name_len"] <= 8:
            err = "캐릭터명 길이는 2~8"
        elif prefix and not re.fullmatch(r"[A-Za-z0-9_]+", prefix):
            err = "아이디 앞글자는 영문/숫자/밑줄만"
        elif len(prefix) >= cfg["id_len"]:
            err = "아이디 앞글자가 아이디 길이보다 짧아야 합니다"
        if err:
            messagebox.showerror("설정 오류", err)
            return
        set_laptop(getattr(self, "_pc_mode", "데스크탑용") == "노트북용")
        set_small(res_small())
        if SMALL and DIST:
            # 640x360: 형 PC 실측 = 보통 글자(PC 그림 0.8배) → 기본은 보통. 큰 글자 PC는 화면크기640.txt에 '큼'
            try:
                _big640 = open(os.path.join(BASE_DIR, "화면크기640.txt"), encoding="utf-8").read().strip() == "큼"
            except Exception:
                _big640 = False
            set_laptop(_big640)
        set_small_normal(SMALL and DIST and not LAPTOP)
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                if test_mode():
                    f.write(time.strftime("%H:%M:%S ") + "🧪 테스트 모드: 계정 기록 안 함 · 오늘 한 계정도 다시 · 다이아 0이어도 거래까지 · 05시 안 기다림\n")
                f.write(time.strftime("%H:%M:%S ") + f"🖥 게임 창 {res_name()} · 게임 글자 "
                        + ("큼 (노트북 그림)" if LAPTOP else "보통 (PC 그림)") + "\n")
        except Exception:
            pass
        run_steps = (lap_transform_steps(self.steps, geom=not SMALL_NORMAL)
                     if (LAPTOP or SMALL_NORMAL) and lap_info() else self.steps)
        run_steps = test_steps(small_steps(dist_anim_steps(dist_name_steps(dist_drop_steps(run_steps)))))
        templates = {}
        for s in run_steps:
            for _, f, _ in step_images(s):
                if f and f not in templates and img_exists((f)):
                    templates[f] = imread_gray(img_path(f))
        self.stop_flag.clear()
        self.running = True
        threading.Thread(target=self._worker,
                         args=([dict(s) for s in run_steps], templates, cfg, from_index, resume_acc),
                         daemon=True).start()

    def stop(self):
        self.stop_flag.set()

    # ---------- 자동 업데이트 (kenpa 저장소) ----------
    def _git(self, *args, timeout=60):
        import subprocess
        kw = {}
        if sys.platform == "win32":
            kw["creationflags"] = 0x08000000          # 검은 창 안 띄움
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        # 매크로를 관리자 권한으로 켜면 git이 '다른 사용자 폴더'라며 거부함 → safe.directory 로 허용
        r = subprocess.run(["git", "-c", "safe.directory=*", "-C", BASE_DIR] + list(args),
                           capture_output=True, text=True, encoding="utf-8", errors="ignore",
                           timeout=timeout, env=env, **kw)
        self._git_err = (r.stderr or "").strip().splitlines()[-1:] or [""]
        self._git_err = self._git_err[0][:160]
        return r.returncode, (r.stdout or "").strip()

    def _repo_name(self):
        return "linMmacro" if DIST else "kenpa"

    def _zip_check(self):
        """git 없이: 깃허브의 image_macro.py 버전 숫자만 읽어서 비교 (git 없는 PC용)"""
        import urllib.request
        if time.time() - getattr(self, "_zip_last", 0) < 170:
            return                      # 3분에 한 번만
        self._zip_last = time.time()
        try:
            url = f"https://raw.githubusercontent.com/MeokJoo/{self._repo_name()}/main/image_macro.py?t={int(time.time())}"
            with urllib.request.urlopen(url, timeout=20) as r:
                head = r.read(4096).decode("utf-8", "ignore")
            m = re.search(r'APP_VERSION = "(\d+)"', head)
        except Exception as e:
            self._upd_note(f"업데이트 확인 안 됨 (git 없음, 인터넷 받기 실패): {e}")
            return
        if not m:
            return
        self._upd_note("")
        newv = m.group(1)
        if int(newv) <= int(APP_VERSION) or getattr(self, "_upd_asked", None) == "zip" + newv:
            return
        self._upd_asked = "zip" + newv
        self._upd_zip = True
        self.ui(lambda: self._upd_prompt(f"ver.{newv} (git 없이 압축으로 받음)"))

    def _zip_apply(self):
        """깃허브에서 압축(zip)으로 받아서 이 폴더에 덮어쓰기 (계정·기록·내그림은 압축에 없어서 그대로)"""
        import urllib.request, zipfile, io
        url = f"https://codeload.github.com/MeokJoo/{self._repo_name()}/zip/refs/heads/main"
        with urllib.request.urlopen(url, timeout=120) as r:
            data = r.read()
        z = zipfile.ZipFile(io.BytesIO(data))
        names = [n for n in z.namelist() if not n.endswith("/")]
        root = names[0].split("/")[0] + "/" if names else ""
        n_ok = 0
        for n in names:
            rel = n[len(root):] if n.startswith(root) else n
            if not rel:
                continue
            dst = os.path.join(BASE_DIR, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".새것"
            with open(tmp, "wb") as f:
                f.write(z.read(n))
            os.replace(tmp, dst)
            n_ok += 1
        return n_ok

    def _upd_check(self):
        """1분마다 저장소에 새 버전이 있는지 확인 → 있으면 팝업"""
        def work():
            try:
                if not os.path.isdir(os.path.join(BASE_DIR, ".git")):
                    self._zip_check()        # git 연결이 없으면 → 압축으로 확인·업데이트
                    return
                try:
                    rc = self._git("fetch", "-q", "origin", "main")[0]
                except FileNotFoundError:
                    self._zip_check()        # git 프로그램이 없으면 → 압축으로 확인·업데이트
                    return
                except Exception as e:
                    self._upd_note(f"업데이트 확인 안 됨: {e}")
                    return
                if rc != 0:
                    self._upd_note("업데이트 확인 안 됨: 깃허브 연결 실패 → " + (getattr(self, "_git_err", "") or "이유 모름"))
                    return
                self._upd_note("")
                head = self._git("rev-parse", "HEAD")[1]
                remote = self._git("rev-parse", "origin/main")[1]
                if not remote or head == remote or getattr(self, "_upd_asked", None) == remote:
                    return
                # 내 쪽이 더 새 것이면(원격이 내 조상) 묻지 않음
                if self._git("merge-base", "--is-ancestor", "origin/main", "HEAD")[0] == 0:
                    return
                subj = self._git("log", "-1", "--format=%s", "origin/main")[1]
                self._upd_asked = remote
                self.ui(lambda: self._upd_prompt(subj))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()
        try:
            self.root.after(60 * 1000, self._upd_check)
        except Exception:
            pass

    def _upd_note(self, msg):
        """업데이트 확인이 안 되는 이유 → 실행기록에 한 번만 적기 (같은 이유 반복 안 함)"""
        if msg == getattr(self, "_upd_last_note", ""):
            return
        self._upd_last_note = msg
        if not msg:
            return
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + "⚠ " + msg + f"  (폴더: {BASE_DIR})\n")
        except Exception:
            pass

    def _upd_prompt(self, subj):
        was = bool(self.running)
        msg = (f"새 버전이 올라왔습니다.\n\n  {subj}\n\n지금 업데이트하고 매크로를 다시 켤까요?"
               + ("\n\n(돌리는 중이면: 멈춤 → 업데이트 → 다시 켜서 이어서 실행)" if was else ""))
        # 게임 창들 뒤에 숨어서 안 보이는 일 없게: 매크로 창을 맨 위로 올리고 팝업
        try:
            if self.root.state() == "iconic":
                self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass
        # 5초 뒤 저절로 업데이트 (일일이 안 눌러도 됨) — [이번엔 안 함]을 누르면 이 버전은 건너뜀
        res = {"ok": True}
        d = tk.Toplevel(self.root)
        d.title("매클 업데이트")
        d.attributes("-topmost", True)
        ttk.Label(d, text=f"새 버전이 올라왔습니다.\n\n  {subj}"[:300], wraplength=460, justify="left").pack(padx=16, pady=(14, 6))
        cnt = tk.StringVar()
        ttk.Label(d, textvariable=cnt, font=("맑은 고딕", 12, "bold")).pack(padx=16, pady=6)
        bf = ttk.Frame(d)
        bf.pack(pady=(4, 12))
        left = [5]

        def _close(ok):
            res["ok"] = ok
            try:
                d.destroy()
            except Exception:
                pass
        ttk.Button(bf, text="지금 업데이트", command=lambda: _close(True)).pack(side="left", padx=6)
        ttk.Button(bf, text="이번엔 안 함", command=lambda: _close(False)).pack(side="left", padx=6)

        def _tick():
            if not d.winfo_exists():
                return
            if left[0] <= 0:
                _close(True)
                return
            cnt.set(f"{left[0]}초 뒤 업데이트합니다" + (" (지금 계정 끝나면 업데이트 → 다시 켜서 이어서)" if was else ""))
            left[0] -= 1
            d.after(1000, _tick)
        _tick()
        try:
            d.lift()
            d.focus_force()
            self.root.wait_window(d)
        finally:
            try:
                self.root.attributes("-topmost", False)
            except Exception:
                pass
        if not res["ok"]:
            return

        def work():
            try:
                if self.running and not getattr(self, "_recovering", False):
                    # 하던 계정은 끝까지 하고 멈춤 (중간에 끊으면 그 계정 게임 창이 남아 창이 3개 됨)
                    self._upd_pending = True
                    self._upd_wait_start = time.time()
                    self.ui(lambda: self.status.set("업데이트: 지금 계정 끝나면 업데이트 (최대 10분)"))
                    end = time.time() + 600
                    while self.running and time.time() < end:
                        time.sleep(0.5)
                        # 계정이 막혀서(20초 넘게 아무것도 못 누름) 안 끝나면 → 기다리지 말고 바로 업데이트
                        if time.time() - getattr(self, "_last_fire_t", time.time()) > 20 \
                                and time.time() - getattr(self, "_upd_wait_start", time.time()) > 20:
                            break
                if self.running:
                    self.stop_flag.set()
                    self.ui(lambda: self.status.set("업데이트: 지금 하던 것 멈추는 중..."))
                    end = time.time() + 120
                    while self.running and time.time() < end:
                        time.sleep(0.5)
                self._upd_pending = False
                try:
                    self._ensure_prev_closed()        # 하던 계정 게임 창은 끄고 (다시 켜면 다음 계정부터)
                except Exception:
                    pass
                if getattr(self, "_upd_zip", False):
                    try:
                        self._zip_apply()
                    except Exception as e:
                        self._upd_asked = None
                        self.ui(lambda e=e: messagebox.showerror("매클 업데이트", f"업데이트 실패 (압축 받기): {e}"))
                        return
                    self._upd_zip = False
                else:
                    rc, out = self._git("reset", "-q", "--hard", "origin/main")
                    if rc != 0:
                        self.ui(lambda: messagebox.showerror("매클 업데이트", "업데이트 실패 (git). 업데이트.bat 으로 해 주세요."))
                        return
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + f"⬆ 업데이트 → {subj} · 다시 켬\n")
                except Exception:
                    pass
                args = [sys.executable, os.path.abspath(__file__)]
                if getattr(self, "cur_path", None):
                    args.append(self.cur_path)
                if was:
                    args.append("--autostart")
                self.ui(lambda: self._restart(args))
            except Exception as e:
                self.ui(lambda: messagebox.showerror("매클 업데이트", f"업데이트 실패: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _restart(self, args):
        import subprocess
        try:
            kw = {}
            if sys.platform == "win32":
                kw["creationflags"] = 0x00000008      # DETACHED_PROCESS
            subprocess.Popen(args, cwd=BASE_DIR, **kw)
        finally:
            try:
                self.root.destroy()
            except Exception:
                pass
            os._exit(0)

    def _corner(self):
        x, y = self.ms.position
        if x <= 2 and y <= 2:
            self.stop_flag.set()
            return True
        return False

    def _wait(self, seconds):
        end = time.perf_counter() + seconds
        while not self.stop_flag.is_set():
            if self._corner():
                return False
            remain = end - time.perf_counter()
            if remain <= 0:
                return True
            time.sleep(min(remain, 0.05))
        return False

    def _click(self, x, y, clicks):
        _h = getattr(self, "_auto_h", None)
        if _h and abs(_h["p"][0] - x) <= 30 and abs(_h["p"][1] - y) <= 30:
            _h["on"] = time.perf_counter()    # AUTO를 방금 눌렀음 → 2.5초 동안은 다시 안 누름 (켜지는 데 시간 걸림)
        self.last_click = (int(x), int(y))
        _back = None
        if DIST and sys.platform == "win32":
            # 누를 자리의 창이 앞(활성)이 아니면 먼저 앞으로 → 첫 클릭이 '창 선택'에만 먹히지 않게
            # (통장 창 수락 → 게임 창 다이아 칸처럼 창을 오가며 누를 때)
            try:
                import ctypes
                from ctypes import wintypes
                u = ctypes.windll.user32
                u.WindowFromPoint.restype = wintypes.HWND
                u.GetAncestor.restype = wintypes.HWND
                u.GetForegroundWindow.restype = wintypes.HWND
                hw = u.WindowFromPoint(wintypes.POINT(int(x), int(y)))
                root = u.GetAncestor(hw, 2) if hw else None        # GA_ROOT
                if root and root != u.GetForegroundWindow() and root != getattr(self, "_my_hwnd", None):
                    try:
                        if root == int(self.root.winfo_id()) or root == u.GetAncestor(int(self.root.winfo_id()), 2):
                            root = None                              # 매크로 창 자체는 건드리지 않음
                    except Exception:
                        pass
                    if root:
                        _nh = getattr(self, "_new_client_hwnd", None)
                        if _nh and root != _nh:
                            _back = _nh                  # 다른 창(통장) 누른 뒤엔 게임 창을 다시 앞으로 (ESC가 엉뚱한 창에 안 가게)
                        u.SetForegroundWindow(root)
                        time.sleep(0.12)
                        _wr = wintypes.RECT()
                        _title = bool(u.GetWindowRect(root, ctypes.byref(_wr))) and 0 <= int(y) - _wr.top < 45
                        if _title:
                            _title_root = root
                        if u.GetForegroundWindow() != root and not _title:
                            # 윈도우가 막으면 → 그 자리를 한 번 더 눌러서 활성화
                            # (제목줄은 빼고: 제목줄을 두 번 누르면 '더블클릭 = 창 최대화'가 됨)
                            self.ms.position = (x, y)
                            time.sleep(0.05)
                            self.ms.press(mouse.Button.left)
                            time.sleep(0.06)
                            self.ms.release(mouse.Button.left)
                            time.sleep(0.2)
            except Exception:
                pass
        self.ms.position = (x + 1, y)
        time.sleep(0.03)
        self.ms.position = (x, y)
        time.sleep(0.08)
        for _ in range(clicks):
            self.ms.press(mouse.Button.left)
            time.sleep(0.06)
            self.ms.release(mouse.Button.left)
            time.sleep(0.08)
        if DIST and sys.platform == "win32":
            # 게임 창이 최대화돼 버렸으면(제목줄 더블클릭 등) 바로 원래 크기로
            try:
                import ctypes
                from ctypes import wintypes
                u = ctypes.windll.user32
                u.WindowFromPoint.restype = wintypes.HWND
                u.GetAncestor.restype = wintypes.HWND
                hw = u.WindowFromPoint(wintypes.POINT(int(x), int(y)))
                rt = u.GetAncestor(hw, 2) if hw else None
                if rt and u.IsZoomed(rt):
                    time.sleep(0.3)
                    u.ShowWindow(rt, 9)            # SW_RESTORE
                    time.sleep(0.4)
            except Exception:
                pass
        if _back:
            try:
                import ctypes
                time.sleep(0.05)
                ctypes.windll.user32.SetForegroundWindow(_back)
            except Exception:
                pass

    def _new_client_rect(self):
        """이번 계정의 새 게임 창 영역 (왼, 위, 오른, 아래)
        ① 이번 계정에서 이미 찾아 둔 창(핸들)이 살아 있으면 그 창
        ② 제목이 딱 '리니지M'(캐릭터 이름이 아직 안 붙은 창) 중 가장 큰 창 → 핸들 기억
           (본캐·ewfw는 제목에 이름이 붙어 있어서 크기가 커도 절대 안 잡힘)
        ③ 그것도 없으면: 이름 없는 큰 창 / 화면에서 직접 찾기"""
        self._new_client_hwnd = None
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                u = ctypes.windll.user32
                wins = []

                @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                def cb(h, _l):
                    if u.IsWindowVisible(h):
                        n = u.GetWindowTextLengthW(h)
                        if n:
                            b = ctypes.create_unicode_buffer(n + 1)
                            u.GetWindowTextW(h, b, n + 1)
                            t = b.value.strip()
                            if t.startswith("리니지M"):
                                r = wintypes.RECT()
                                u.GetWindowRect(h, ctypes.byref(r))
                                if r.right - r.left > 300 and r.bottom - r.top > 200:
                                    wins.append((r.left, r.top, r.right, r.bottom, h, t))
                    return True
                u.EnumWindows(cb, 0)
                pick = None
                keep = getattr(self, "_client_hwnd", None)
                if keep:
                    pick = next((w for w in wins if w[4] == keep), None)
                if pick is None:
                    # 이름 없는 '리니지M' 창 중 큰 것(가로 900 이상)만 — 작게 둔 ewfw 창은 제외
                    pre = getattr(self, "_pre_hwnds", None)
                    if pre is not None:
                        # 접속 버튼 누르기 직전에 이미 있던 창(ewfw·본캐)은 빼고, 새로 생긴 창만
                        fresh = [w for w in wins if w[4] not in pre and w[2] - w[0] >= 600
                                 and not any(k in w[5] for k in ("악몽", "ewfw", "ewjw"))]
                    else:
                        # F9/다시 켠 뒤 (접속 전 창 목록이 없음): 마지막에 쓰던 새 창 → 없으면 위쪽 가운데에 있는 '리니지M' 창
                        fresh = []
                        try:
                            _saved = int(open(os.path.join(BASE_DIR, "새창.txt")).read().strip())
                            fresh = [w for w in wins if w[4] == _saved]
                        except Exception:
                            pass
                        if not fresh:
                            plain = [w for w in wins if w[5] == "리니지M" and w[2] - w[0] >= 600]
                            if plain:
                                with mss.mss() as _sc:
                                    _ms = _sc.monitors[1:]
                                def _topcenter_dist(w):
                                    # 새 창은 모니터 왼쪽 아래에 둠 → 왼쪽 아래 구석에 가까운 창
                                    cx_ = (w[0] + w[2]) / 2
                                    m_ = min(_ms, key=lambda m: abs(m["left"] + m["width"] / 2 - cx_))
                                    return abs(w[0] - m_["left"]) + abs(m_["top"] + m_["height"] - w[3])
                                fresh = [min(plain, key=_topcenter_dist)]
                    if fresh:
                        pick = max(fresh, key=lambda w: (w[2] - w[0]) * (w[3] - w[1]))
                        self._client_hwnd = pick[4]              # 이번 계정 창으로 기억
                        try:
                            with open(os.path.join(BASE_DIR, "새창.txt"), "w") as _f:
                                _f.write(str(int(pick[4])))
                        except Exception:
                            pass
                if pick is None and not keep:
                    # 이름 없는 창이 없을 때만: 본캐·ewfw(이름에 악몽/ewfw)를 뺀 큰 창
                    others = [w for w in wins if w[2] - w[0] >= 600 and w[4] not in (pre or ())
                              and not any(k in w[5] for k in ("악몽", "ewfw", "ewjw"))]
                    if others:
                        with mss.mss() as sc:
                            m = sc.monitors[1]
                        cx, cy = m["left"] + m["width"] / 2, m["top"] + m["height"] / 2
                        pick = min(others, key=lambda r: ((r[0] + r[2]) / 2 - cx) ** 2 + ((r[1] + r[3]) / 2 - cy) ** 2)
                if pick is not None:
                    self._new_client_hwnd = pick[4]
                    # 이 에뮬레이터는 제목줄(리니지M·≡)이 따로 붙어 있어서 Windows 창 영역이 제목줄 아래부터임
                    # → 화면에서 이 창 위치에 맞는 제목줄을 찾아 그 영역(제목줄 포함)을 씀
                    sr = self._client_rect_from_screen(near=pick[:4])
                    if sr:
                        return sr
                    return pick[:4]
                if keep:
                    return None          # 기억한 창이 닫힘 → 다른 창을 대신 잡지 않음
                if getattr(self, "_pre_hwnds", None) is not None:
                    return None          # 접속 뒤 새 창이 아직 안 뜸(로딩 30초~1분) → 본캐·ewfw를 대신 잡지 않고 기다림
            except Exception:
                pass
        return self._client_rect_from_screen()

    def _client_rect_from_screen(self, near=None):
        try:
            tt = imread_gray(img_path("규_기준_타이틀.png")) if img_exists("규_기준_타이틀.png") else None
            mt = imread_gray(img_path("14a_메뉴.png")) if img_exists("14a_메뉴.png") else None
            if tt is None or mt is None:
                return None
            with mss.mss() as sc:
                mon = sc.monitors[0]
                g = cv2.cvtColor(np.array(sc.grab(mon)), cv2.COLOR_BGRA2GRAY)

            def peaks(t, thr=0.85):
                r = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
                h, w = t.shape[:2]
                out = []
                for _ in range(16):
                    _, mv, _, lc = cv2.minMaxLoc(r)
                    if mv < thr:
                        break
                    out.append((mon["left"] + lc[0] + w // 2, mon["top"] + lc[1] + h // 2))
                    r[max(0, lc[1] - h):lc[1] + h, max(0, lc[0] - w):lc[0] + w] = -1
                return out
            # 창이 비활성이면 ≡가 흐려짐 (Windows가 알려준 창 위치(near)가 있으면 더 낮춰도 안전)
            titles, menus = peaks(tt), peaks(mt, 0.6 if near is not None else 0.72)
            best = None
            for (ax, ay) in titles:
                same = [(mx, my) for (mx, my) in menus if abs(my - ay) <= 20 and mx > ax + 150]
                if not same:
                    continue
                mx, my = min(same, key=lambda p: p[0])          # 그 창의 ≡ (제목 오른쪽 첫 ≡)
                width = mx - ax
                if near is not None:
                    # Windows가 알려준 창(near)과 좌우가 맞는 제목줄만
                    L_, R_ = ax - 58, mx + 196
                    if abs(L_ - near[0]) > 60 or abs(R_ - near[2]) > 60 or abs((ay - 22) - near[1]) > 80:
                        continue
                    best = (width, ax, ay, mx)
                    break
                if best is None or width > best[0]:
                    best = (width, ax, ay, mx)
            if not best or (near is None and best[0] < 450):
                return None
            width, ax, ay, mx = best
            L, T = ax - 58, ay - 22
            R = mx + 196
            B = T + int((R - L) * 0.57)
            return (L, T, R, B)
        except Exception:
            return None

    def _find_touch_in_new(self, rect):
        """'화면을 터치해 주세요' 글자를 새 게임 창 안에서만 찾음 (작은 창·큰 창 글자 둘 다, 크기 여러 개)"""
        best = (None, None, 0.0)
        box = (rect[0] - 5, rect[1] - 5, rect[2] + 5, rect[3] + 5)
        for name, scales, thr in (("s2_touch.png", (1.0, 0.97, 1.03, 0.94, 1.06), 0.8),
                                  ("s2_touch2.png", (1.0, 0.97, 1.03, 0.94, 1.06), 0.8),
                                  ("09_화면터치.png", (1.0, 0.95, 1.05, 0.9, 1.1, 0.67, 0.42), 0.8)):
            if not img_exists(name):
                continue
            t0 = imread_gray(img_path(name))
            for k in scales:
                t = t0 if k == 1.0 else cv2.resize(t0, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
                x, y, sc = find_best_for_window(t, thr, box, None, strict=True)
                if x is not None:
                    return x, y, sc
                best = (None, None, max(best[2], sc))
        return best

    def _touch_new(self, s, log):
        """새 게임 창에 '화면을 터치해 주세요'가 뜰 때까지 기다렸다가
        ① 새 창 안에서만 찾고 ② 1초 뒤에도 같은 자리에 그대로 있는지 확인한 다음 ③ 누름
        (창이 뜨자마자/글자가 뜨기 전에 누르지 않음 → 본캐 창을 누르는 일 없음)"""
        if not self._wait(float(s.get("pre_wait", 3.0))):
            return True
        start = time.perf_counter()
        timeout = float(s.get("timeout", 180))
        first = None
        last_log = 0
        while not self.stop_flag.is_set():
            if self._corner():
                return True
            rect = self._new_client_rect()
            if rect is None:
                first = None
                if time.perf_counter() - last_log > 15:
                    last_log = time.perf_counter()
                    log("화면 터치: 새 게임 창 뜨기 기다리는 중")
            else:
                # 이미 클래스 선택 화면(사신 아이콘)이 떠 있으면 → 터치 필요 없음, 바로 다음(사신 누르기)으로
                if img_exists("11_사신.png"):
                    _box = (rect[0] - 5, rect[1] - 5, rect[2] + 5, rect[3] + 5)
                    if find_best_for_window(imread_gray(img_path("11_사신.png")), 0.8, _box, None, strict=True)[0] is not None:
                        log("화면 터치: 사신 아이콘이 이미 보임 → 터치 건너뛰고 바로 사신 선택")
                        return True
                x, y, sc = self._find_touch_in_new(rect)
                if x is None:
                    first = None
                elif first is None or abs(first[0] - x) > 8 or abs(first[1] - y) > 8:
                    first = (x, y, time.perf_counter())       # 처음 봄 → 1초 뒤에 다시 확인
                elif time.perf_counter() - first[2] >= 0.3:
                    log(f"화면 터치: 글자 확인 (일치도 {sc:.2f}) → 터치")
                    if not self._wait(0.05):
                        return True
                    rect = self._new_client_rect() or rect
                    self._activate_new_client()
                    x2, y2, _ = self._find_touch_in_new(rect)
                    if x2 is None:
                        first = None
                        continue
                    self._click(x2, y2, 1)
                    # 사신 아이콘이 뜨면 바로 다음 단계 / 2초 뒤에도 글자가 그대로면 한 번 더
                    _t_s = imread_gray(img_path("11_사신.png")) if img_exists("11_사신.png") else None
                    _end = time.perf_counter() + 2.0
                    while time.perf_counter() < _end and not self.stop_flag.is_set():
                        time.sleep(0.25)
                        rect = self._new_client_rect() or rect
                        if _t_s is not None and find_best_for_window(
                                _t_s, 0.8, (rect[0] - 5, rect[1] - 5, rect[2] + 5, rect[3] + 5), None, strict=True)[0] is not None:
                            return True
                    if self._find_touch_in_new(rect)[0] is not None:
                        log("화면 터치: 그대로 있음 → 한 번 더")
                        self._click(x2, y2, 1)
                    return True
            waited = time.perf_counter() - start
            if waited > timeout:
                return f"'화면을 터치해 주세요'를 {int(timeout)}초 동안 새 게임 창에서 못 찾음"
            time.sleep(0.4)
        return True

    def _save_progress(self, step_memo, no, name):
        """계정별 진행도 기록 (진행도기록.csv) — 어디까지 했는지 / 어디서 막혔는지 확인용"""
        try:
            path = os.path.join(BASE_DIR, "진행도기록.csv")
            new = not os.path.isfile(path)
            acc = getattr(self, "last_acc", None) or {}
            with open(path, "a", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["시간", "아이디", "단계", "진행도", "퀘스트"])
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), acc.get("id", ""),
                            step_memo.split(" (")[0], no, name])
        except Exception:
            pass

    def _auto_track(self, p):
        """스마트 재생 화면 확인마다 AUTO 버튼을 한 번씩 봐 둠 (마지막으로 켜져 보인 시각 기록)"""
        now = time.perf_counter()
        h = getattr(self, "_auto_h", None)
        if h is None or abs(h["p"][0] - p[0]) > 25 or abs(h["p"][1] - p[1]) > 25 or now - h["last"] > 3:
            h = {"p": p, "since": now, "on": -1e9, "last": now}
            self._auto_h = h
        try:
            if self._auto_is_on(*p):
                h["on"] = now
        except Exception:
            pass
        h["last"] = now

    def _auto_on_sure(self, cx, cy):
        """AUTO가 켜져 있으면 버튼 불빛이 깜빡여서(어두워지는 순간) 꺼진 걸로 잘못 볼 수 있음
        → 최근 2.5초 안에 한 번이라도 켜져 보였으면 '켜짐' (꺼짐은 2.5초 내내 꺼져 보일 때만)"""
        now = time.perf_counter()
        h = getattr(self, "_auto_h", None)
        if h and abs(h["p"][0] - cx) <= 25 and abs(h["p"][1] - cy) <= 25 and now - h["last"] < 1.5:
            if self._auto_is_on(cx, cy):
                h["on"] = now
                return True
            if now - h["on"] < AUTO_HOLD:
                return True
            if now - h["since"] >= AUTO_HOLD:
                return False
            wait_until = h["since"] + AUTO_HOLD      # 아직 본 시간이 짧음 → 마저 봄
        else:
            wait_until = now + AUTO_HOLD
        while time.perf_counter() < wait_until and not self.stop_flag.is_set():
            time.sleep(0.2)
            if self._auto_is_on(cx, cy):
                if h:
                    h["on"] = time.perf_counter()
                return True
        return False

    def _auto_is_on(self, cx, cy):
        """AUTO 버튼(cx, cy)이 켜졌는지: 버튼 테두리 '고리' 부분이 빙 둘러 주황색이면 켜짐
        (가운데 글자·주변 캐릭터 색은 안 봄 → 옆에 주황색 캐릭터가 있어도 안 헷갈림)"""
        try:
            K = float(lap_info().get("k", LAP_K)) if LAPTOP and lap_info() else 1.0
            r1, r0 = int(round(19 * K)), int(round(11 * K))
            K2 = K * K
            with mss.mss() as sc:
                im = np.array(sc.grab({"left": int(cx) - r1, "top": int(cy) - r1, "width": 2 * r1 + 1, "height": 2 * r1 + 1}))
            rgb = im[..., :3].astype(np.int32)
            B, G, R = rgb[..., 0], rgb[..., 1], rgb[..., 2]
            yy, xx = np.mgrid[-r1:r1 + 1, -r1:r1 + 1]
            d = np.sqrt(xx ** 2 + yy ** 2)
            ring = (d >= r0) & (d <= r1)
            # ① 가운데 'AUTO' 글자가 주황/빨강이면 켜짐 (꺼지면 흰 글자)
            txt = (np.abs(yy) <= 6 * K) & (np.abs(xx) <= 9 * K)
            red_txt = (R > 150) & (R - B > 70) & (R - G > 30) & txt
            if int(red_txt.sum()) >= 40 * K2:
                if img_exists("규_AUTO켜짐글자.png"):
                    _t = cv2.imread(img_path("규_AUTO켜짐글자.png"))
                    if _t is not None and _t.shape[0] < im.shape[0] and _t.shape[1] < im.shape[1]:
                        _sc = cv2.minMaxLoc(cv2.matchTemplate(np.ascontiguousarray(im[..., :3]), _t, cv2.TM_CCOEFF_NORMED))[1]
                        if _sc >= 0.7:          # 글자 모양이 'AUTO'일 때만 (옆 캐릭터 색 무시)
                            return True
            # ② 테두리 고리가 빙 둘러 주황색이면 켜짐
            org = (R > 170) & (G > 70) & (G < 200) & (B < 110) & (R - B > 90) & ring
            if int(org.sum()) < 110 * K2:
                return False
            # 고리 네 방향(위·아래·왼쪽·오른쪽) 모두에 주황색이 있어야 켜짐 (한쪽만 주황이면 캐릭터)
            quads = [org[:r1, :].sum(), org[r1 + 1:, :].sum(), org[:, :r1].sum(), org[:, r1 + 1:].sum()]
            return min(int(q) for q in quads) >= 15 * K2
        except Exception:
            return False

    def _is_receiver_hwnd(self, h):
        """그 창이 통장(받는 캐릭터) 창인지 — 받는창위치.txt 자리(±25)에 있는 창"""
        if not h or sys.platform != "win32":
            return False
        try:
            pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                             encoding="utf-8").read().strip().split(","))[:2]
            r = self._win_rect(h)
            return bool(r) and abs(r[0] - pos[0]) <= 25 and abs(r[1] - pos[1]) <= 25
        except Exception:
            return False

    def _keys_ok(self):
        """키(ESC 등)를 보내기 전: 맨 앞 창이 통장 창이면 이번 계정 창을 앞으로 → 그래도 통장이면 키 안 보냄
        (통장 창에 ESC가 가면 '게임 종료?' 창이 떠서 통장이 꺼질 뻔함)"""
        if sys.platform != "win32":
            return True
        if DIST:
            # 배포판: ESC 같은 키는 '이번 계정 창'이 맨 앞일 때만 보냄
            # (이번 창이 이미 꺼졌거나 통장 창이 앞이면 → 통장에 ESC가 가서 '게임을 종료하시겠습니까?'가 뜸)
            try:
                u = ctypes.windll.user32
                u.GetAncestor.restype = ctypes.c_void_p
                u.GetForegroundWindow.restype = ctypes.c_void_p
                me = self._my_root()
                if not me or self._is_receiver_hwnd(me):
                    return False                  # 이번 계정 창이 없음(이미 꺼짐) → 키 안 보냄
                fg = u.GetAncestor(u.GetForegroundWindow(), 2)
                if fg and int(fg) == int(me):
                    return True
                u.ShowWindow(ctypes.c_void_p(me), 9)
                u.SetForegroundWindow(ctypes.c_void_p(me))
                time.sleep(0.25)
                fg = u.GetAncestor(u.GetForegroundWindow(), 2)
                if fg and int(fg) == int(me):
                    return True
                # 앞으로 못 올림: 맨 앞 창이 리니지M 창(통장 등)이면 안 보냄, 아니면(매크로 창 등) 보냄
                n = u.GetWindowTextLengthW(ctypes.c_void_p(fg)) if fg else 0
                b_ = ctypes.create_unicode_buffer(n + 1)
                if fg:
                    u.GetWindowTextW(ctypes.c_void_p(fg), b_, n + 1)
                return not b_.value.startswith("리니지M")
            except Exception:
                return True
        try:
            u = ctypes.windll.user32
            fg = u.GetAncestor(u.GetForegroundWindow(), 2)
            if not self._is_receiver_hwnd(fg):
                return True
            for h in (getattr(self, "_new_client_hwnd", None), getattr(self, "_client_hwnd", None)):
                if h and u.IsWindow(h) and not self._is_receiver_hwnd(h):
                    u.SetForegroundWindow(h)
                    time.sleep(0.25)
                    if not self._is_receiver_hwnd(u.GetAncestor(u.GetForegroundWindow(), 2)):
                        return True
            rr = self._new_client_rect() if hasattr(self, "_new_client_rect") else None
            if rr and not self._is_receiver_hwnd(self._root_at(int(rr[0] + (rr[2] - rr[0]) * 0.45), int(rr[1] + 20))):
                # 이번 계정 창 제목줄 빈 곳을 눌러서 앞으로
                self._click(int(rr[0] + (rr[2] - rr[0]) * 0.45), int(rr[1] + 20), 1)
                time.sleep(0.25)
                if not self._is_receiver_hwnd(u.GetAncestor(u.GetForegroundWindow(), 2)):
                    return True
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + "🛡 통장 창이 맨 앞 → ESC 등 키를 안 보냄 (통장 종료창 방지)\n")
            except Exception:
                pass
            return False
        except Exception:
            return True

    def _client_org(self):
        """640 게임 화면(640x360) 왼쪽 위 화면 좌표 — 제목줄 X 버튼 자리로 계산 (X 가운데 - (620, -18))"""
        p = self._find_close_x()
        return (p[0] - 620, p[1] + 18) if p else None

    def _fixed640_mail(self, log):
        """640: 메뉴(≡) → 출석체크 → 닫기 → 메뉴 → 우편함 → 모두 받기 → 닫기 · 메뉴판 X
        버튼은 고정 자리. PC마다 게임 안 UI 크기만 1배/1.25배 두 가지라 처음 한 번 메뉴판을 보고 정함.
        메뉴판이 열렸는지 = 출석체크·우편함 아이콘이 제자리에 보이는지 → 열려 있으면 ≡ 를 절대 다시 안 누름"""
        o = self._client_org()
        if not o:
            log("📌 출석·우편: 게임 창 X 버튼을 못 찾음 → 그림 찾기 방식으로")
            return False
        ox, oy = o
        T = {}
        for k, n in (("X", "마_메뉴X.png"), ("menu", "마_메뉴버튼.png"), ("att", "마_출석체크.png"),
                     ("mail", "마_우편함.png"), ("all", "마_모두받기.png")):
            fp = os.path.join(IMG_DIR, n)      # 800 원본 그림 (×0.8 = 형 PC, ×1.0 = 친구 PC)
            T[k] = cv2.imdecode(np.fromfile(fp, dtype=np.uint8), cv2.IMREAD_GRAYSCALE) if os.path.isfile(fp) else None
        te = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
        P = {"X": (622, 18), "menu": (621, 20), "att": (534, 84), "mail": (560, 132)}   # UI 1배 고정 자리
        KS = [self._f640_K] if getattr(self, "_f640_K", None) else [1.0, 1.25]

        def pos(k, K):
            x, y = P[k]
            return int(round(640 - (640 - x) * K)), int(round(y * K))

        def shot():
            try:
                with mss.mss() as sc:
                    return cv2.cvtColor(np.array(sc.grab({"left": ox, "top": oy, "width": 640, "height": 360})),
                                        cv2.COLOR_BGRA2GRAY)
            except Exception:
                return None

        def score(g, k, K, box=None):
            t = T.get(k)
            if t is None or g is None:
                return 0.0, None
            t = cv2.resize(t, None, fx=0.8 * K, fy=0.8 * K, interpolation=cv2.INTER_AREA)
            h, w = t.shape
            if box is None:
                x, y = pos(k, K)
                box = (max(0, x - w // 2 - 12), max(0, y - h // 2 - 12), min(640, x + w // 2 + 12), min(360, y + h // 2 + 12))
            sub = g[box[1]:box[3], box[0]:box[2]]
            if sub.shape[0] < h or sub.shape[1] < w:
                return 0.0, None
            _, v, _, l = cv2.minMaxLoc(cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED))
            return float(v), (box[0] + l[0] + w // 2, box[1] + l[1] + h // 2)

        def panel(g):
            """메뉴판이 열려 있으면 UI 크기(K), 아니면 None"""
            best = (0.0, None)
            for K in KS:
                v = max(score(g, "att", K)[0], score(g, "mail", K)[0])
                if v > best[0]:
                    best = (v, K)
            if best[0] >= 0.75:
                if getattr(self, "_f640_K", None) != best[1]:
                    self._f640_K = best[1]
                    log(f"📌 게임 안 UI 크기 {best[1]}배로 확인")
                return best[1]
            return None

        def click(xy, why):
            if self.stop_flag.is_set() or not xy:
                return
            self._click(ox + xy[0], oy + xy[1], 1)
            log(f"📌 {why} (고정 자리 {xy[0]},{xy[1]})")

        def esc(why):
            if self._keys_ok():
                self._tap(keyboard.Key.esc)
                log(f"📌 {why} (ESC)")
            time.sleep(1.0)
            if te is not None:   # ESC가 남아 '게임을 종료하시겠습니까?' → 취소
                try:
                    with mss.mss() as sc:
                        g = cv2.cvtColor(np.array(sc.grab({"left": ox - 20, "top": oy - 40, "width": 700, "height": 420})),
                                         cv2.COLOR_BGRA2GRAY)
                    _, v, _, l = cv2.minMaxLoc(cv2.matchTemplate(g, te, cv2.TM_CCOEFF_NORMED))
                    if v >= 0.85:
                        self._click(int(ox - 20 + l[0] + te.shape[1] // 2 - 88),
                                    int(oy - 40 + l[1] + te.shape[0] // 2 + 80), 1)
                        log("📌 '게임 종료?' 창 → 취소")
                        time.sleep(1.0)
                except Exception:
                    pass

        def open_panel():
            for _ in range(5):
                if self.stop_flag.is_set():
                    return None
                g = shot()
                K = panel(g)
                if K:
                    return K
                m = max(((score(g, "menu", K2)[0], K2) for K2 in KS), key=lambda t: t[0])
                x = max(score(g, "X", K2)[0] for K2 in KS)
                if m[0] >= 0.68:
                    click(pos("menu", m[1]), "메뉴(≡) 열기")
                    time.sleep(1.8)
                elif x >= 0.8:   # 다른 창(오른쪽 위 X 있음)이 ≡ 를 가림 → 닫기
                    esc("열린 창 닫기")
                else:            # 아직 화면 준비 중일 수 있음 → 잠깐 기다렸다 ≡ 자리(두 크기 공통) 누름
                    time.sleep(1.5)
                    if not panel(shot()):
                        click((618, 23), "메뉴(≡) 열기")
                        time.sleep(1.8)
            return panel(shot())

        # ① 출석체크
        K = open_panel()
        if K:
            click(pos("att", K), "메뉴 → 출석체크")
            time.sleep(2.5)
            if not panel(shot()):
                esc("출석 창 닫기")
                time.sleep(0.5)
        else:
            log("📌 메뉴판이 안 열림 → 우편함 다시 시도")
        # ② 우편함 → 모두 받기
        done = False
        K = open_panel()
        if K:
            click(pos("mail", K), "메뉴 → 우편함")
            time.sleep(2.2)
            for _ in range(4):
                g = shot()
                v, xy = max((score(g, "all", K2, (300, 200, 640, 360)) for K2 in (1.0, 1.25)), key=lambda t: t[0])
                if v >= 0.8:
                    click(xy, "우편함: 모두 받기")
                    time.sleep(3.0)
                    done = True
                    break
                time.sleep(1.0)
            esc("우편함 닫기")
        if not done:
            log("📌 우편함 '모두 받기'를 못 봄 → 그냥 다음으로")
        # ③ 메뉴판이 남아 있으면 오른쪽 위 X로 닫기 (통장 캐릭터 가림)
        for _ in range(2):
            K = panel(shot())
            if not K:
                break
            esc("메뉴판 닫기")        # X 그림은 안 누름 — ESC로만 닫음
            time.sleep(0.5)
        return True

    def _find_close_x(self):
        """이번 계정 창 제목줄 오른쪽의 X(닫기) 버튼 자리 — 못 찾으면 None"""
        try:
            nrc = self._new_client_rect()
            if not nrc or not img_exists("창X버튼.png"):
                return None
            t = imread_gray(img_path("창X버튼.png"))
            box = {"left": int(nrc[0]), "top": int(nrc[1]), "width": int(nrc[2] - nrc[0]), "height": 45}
            with mss.mss() as sc:
                g = cv2.cvtColor(np.array(sc.grab(box)), cv2.COLOR_BGRA2GRAY)
            r = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
            _, v, _, l = cv2.minMaxLoc(r)
            if v < 0.85:
                return None
            return int(nrc[0] + l[0] + t.shape[1] // 2), int(nrc[1] + l[1] + t.shape[0] // 2)
        except Exception:
            return None

    def _x_on_my_window(self, x, y):
        """끄기 X 자리가 이번 계정 창(제목줄) 안인지 — 아니고 통장·다른 리니지M 창 위면 False"""
        try:
            nrc = self._new_client_rect()
            if nrc and nrc[0] - 4 <= x <= nrc[2] + 4 and nrc[1] - 4 <= y <= nrc[1] + 45:
                return True               # 이번 계정 창 제목줄 → 누름
            if self._is_receiver_hwnd(self._root_at(x, y)):
                return False              # 통장 창 → 절대 안 누름
            if DIST:
                for o in self._other_lineage_rects():
                    if o[0] <= x <= o[2] and o[1] <= y <= o[3]:
                        return False      # 다른 리니지M 창 위 → 안 누름
            return True
        except Exception:
            return True

    def _trade_pos_load(self):
        """거래 버튼 자리 (파일에서 한 번 읽음)"""
        if not hasattr(self, "_trade_pos"):
            self._trade_pos = {}
            try:
                with open(os.path.join(BASE_DIR, "거래버튼자리.json"), encoding="utf-8") as _f:
                    self._trade_pos = {k: tuple(v) for k, v in json.load(_f).items()}
            except Exception:
                pass
        return True

    def _my_root(self):
        """이번 계정 게임 창의 맨 위(최상위) 창 핸들 — 살아 있지 않으면 None"""
        try:
            u = ctypes.windll.user32
            me = getattr(self, "_new_client_hwnd", None) or getattr(self, "_client_hwnd", None)
            if not me or not u.IsWindow(me):
                return None
            u.GetAncestor.restype = ctypes.c_void_p
            return u.GetAncestor(me, 2) or me
        except Exception:
            return None

    def _on_my_window(self, x, y):
        """그 자리가 이번 계정 게임 창 위인지 (창 핸들 또는 창 영역으로 확인)"""
        mr = self._my_root()
        if not mr:
            return False
        try:
            rt = self._root_at(x, y)
            if rt and int(rt) == int(mr):
                return True
            nrc = self._new_client_rect()
            return bool(nrc) and nrc[0] - 4 <= x <= nrc[2] + 4 and nrc[1] - 4 <= y <= nrc[3] + 4 \
                and not self._is_receiver_hwnd(rt)
        except Exception:
            return True

    def _fix_recv_exit_dialog(self, log=None):
        """통장(다른 리니지M) 창에 '게임을 종료하시겠습니까?'가 떠 있으면 → [취소] (통장이 꺼지지 않게)"""
        if not DIST or sys.platform != "win32" or not img_exists("마_게임종료문구.png"):
            return False
        try:
            u = ctypes.windll.user32
            me_alive = bool(self._my_root())
            t = imread_gray(img_path("마_게임종료문구.png"))
            with mss.mss() as sc:
                mon = sc.monitors[0]
                g = cv2.cvtColor(np.array(sc.grab(mon)), cv2.COLOR_BGRA2GRAY)
            done = False
            for k in (1.0, 1.25, 0.8, 1.1, 1.5):
                tt = t if k == 1.0 else cv2.resize(t, None, fx=k, fy=k)
                if tt.shape[0] >= g.shape[0] or tt.shape[1] >= g.shape[1]:
                    continue
                r = cv2.matchTemplate(g, tt, cv2.TM_CCOEFF_NORMED)
                for _ in range(3):
                    _, v, _, lc = cv2.minMaxLoc(r)
                    if v < 0.85:
                        break
                    x = mon["left"] + lc[0] + tt.shape[1] // 2
                    y = mon["top"] + lc[1] + tt.shape[0] // 2
                    r[max(0, lc[1] - 20):lc[1] + 20, max(0, lc[0] - 40):lc[0] + 40] = -1
                    if me_alive and self._on_my_window(x, y):
                        continue                  # 이번 계정 창의 종료창 → 그건 원래대로(확인)
                    self._click(int(x - 90 * k), int(y + 80 * k), 1)     # [취소]
                    done = True
                    msg = "🛡 통장 창에 '게임을 종료하시겠습니까?' → [취소] 누름 (통장 안 꺼지게)"
                    (log or (lambda m: None))(msg)
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
                    except Exception:
                        pass
                    time.sleep(0.6)
                if done:
                    break
            return done
        except Exception:
            return False

    def _root_at(self, x, y):
        try:
            import ctypes.wintypes as wt
            u = ctypes.windll.user32
            u.WindowFromPoint.restype = wt.HWND
            h = u.WindowFromPoint(wt.POINT(int(x), int(y)))
            return u.GetAncestor(h, 2) if h else None      # GA_ROOT
        except Exception:
            return None

    def _ensure_prev_closed(self):
        """지난 계정 게임 창(hwnd)이 안 꺼지고 남아 있으면 끄기 (창 3개 뜨는 것 방지)
        ESC(거래창·팝업 닫기) → 창 닫기 + 종료 확인 → 그래도 안 꺼지면 그 창 프로그램만 강제 종료"""
        h = getattr(self, "_client_hwnd", None)
        if not h or sys.platform != "win32":
            return
        try:
            import ctypes
            import ctypes.wintypes as wt
            u = ctypes.windll.user32
            if not u.IsWindow(h):
                return
            if self._is_receiver_hwnd(h):
                self._client_hwnd = None
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + "🛡 끄려던 창이 통장 창 자리 → 안 끔\n")
                return
            path = os.path.join(BASE_DIR, "실행기록.txt")

            def _log(m):
                try:
                    with open(path, "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + m + "\n")
                except Exception:
                    pass
            _log("🧹 지난 계정 게임 창이 아직 켜져 있음 → 끄기")
            q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
            for _try in range(2):
                if self.stop_flag.is_set():
                    return
                try:
                    u.ShowWindow(h, 9)
                    u.SetForegroundWindow(h)
                except Exception:
                    pass
                time.sleep(0.4)
                for _ in range(2):
                    self._tap(keyboard.Key.esc)          # 거래창·팝업 닫기
                    time.sleep(0.5)
                u.PostMessageW(h, 0x0010, 0, 0)          # 창 닫기 (WM_CLOSE)
                end = time.perf_counter() + 8
                while time.perf_counter() < end and u.IsWindow(h) and not self.stop_flag.is_set():
                    if q is not None:
                        qx, qy, _q = find_on_screen(q, 0.85)
                        if qx is not None:
                            self._click(qx + 88, qy + 80, 1)   # '게임을 종료하시겠습니까?' 확인
                            time.sleep(1.0)
                    time.sleep(0.4)
                if not u.IsWindow(h):
                    _log("🧹 지난 계정 창 꺼짐")
                    return
            # 그래도 남아 있음 → 그 창의 프로그램만 강제 종료 (받는 창·본캐 창과 같은 프로그램이면 안 함)
            pid = wt.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            others = set()
            for oh in self._list_lineage_hwnds():
                if oh != h:
                    op = wt.DWORD()
                    u.GetWindowThreadProcessId(oh, ctypes.byref(op))
                    others.add(op.value)
            if pid.value and pid.value not in others:
                hp = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid.value)   # PROCESS_TERMINATE
                if hp:
                    ctypes.windll.kernel32.TerminateProcess(hp, 0)
                    ctypes.windll.kernel32.CloseHandle(hp)
                    time.sleep(3)
                    _log("🧹 지난 계정 창 강제 종료")
                    return
            _log("🧹 지난 계정 창을 못 끔 (다른 창과 같은 프로그램) → 그대로 진행")
        except Exception:
            pass

    def _client_alive(self):
        """기억해 둔 이번 계정 게임 창(hwnd)이 아직 살아 있는지"""
        h = getattr(self, "_client_hwnd", None)
        if not h or sys.platform != "win32":
            return True
        try:
            import ctypes
            return bool(ctypes.windll.user32.IsWindow(h))
        except Exception:
            return True

    def _waiting_new_window(self, rect=None):
        """Windows에서 접속 직전 창 목록을 기억해 뒀는데 새 창을 아직 못 잡은 상태인지
        (이때는 화면에서 아무 창이나 찾으면 본캐 '악몽' 창을 잘못 누르게 됨)"""
        return sys.platform == "win32" and getattr(self, "_pre_hwnds", None) is not None \
            and not getattr(self, "_client_hwnd", None) and rect is None

    def _list_lineage_hwnds(self):
        if sys.platform != "win32":
            return set()
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            out = set()

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def cb(h, _l):
                n = u.GetWindowTextLengthW(h)
                if n:
                    b = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, b, n + 1)
                    if b.value.strip().startswith("리니지M") and "접속기" not in b.value:
                        cb_ = ctypes.create_unicode_buffer(64)
                        u.GetClassNameW(h, cb_, 64)
                        if cb_.value not in ("#32770", "Ghost"):     # 알림창·'응답 없음' 대신 그려진 창은 빼고
                            out.add(h)
                return True
            u.EnumWindows(cb, 0)
            return out
        except Exception:
            return set()

    def _b_window_rects(self):
        """받는 캐릭터 창 위치들: 이번 새 창·본캐('악몽')를 뺀, 화면에 떠 있는 리니지M 창"""
        if sys.platform != "win32":
            return []
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            me = {getattr(self, "_new_client_hwnd", None), getattr(self, "_client_hwnd", None)}
            out = []
            for h in self._list_lineage_hwnds():
                if h in me or not u.IsWindowVisible(h) or u.IsIconic(h):
                    continue
                n = u.GetWindowTextLengthW(h)
                b = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, b, n + 1)
                if "악몽" in b.value:
                    continue
                r = wintypes.RECT()
                if u.GetWindowRect(h, ctypes.byref(r)) and r.right - r.left > 300 and r.bottom - r.top > 200:
                    out.append((r.left, r.top, r.right, r.bottom))
            if DIST and SMALL and len(out) > 1:
                # 640: 통장 창은 640 크기 → 큰 창(본캐 등)은 빼고 찾음 (다른 창의 비슷한 버튼을 안 누르게)
                small_ = [o for o in out if o[2] - o[0] < 740]
                if small_:
                    return small_
            return out
        except Exception:
            return []

    def _work_bottom(self, x, y):
        """그 모니터에서 작업표시줄을 뺀 화면의 아래쪽 끝 (윈도우만)"""
        if sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes

            class MI(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            u = ctypes.windll.user32
            hm = u.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)
            mi = MI()
            mi.cbSize = ctypes.sizeof(MI)
            if hm and u.GetMonitorInfoW(hm, ctypes.byref(mi)):
                return int(mi.rcWork.bottom)
        except Exception:
            pass
        return None

    def _launcher_rect(self):
        """접속기 창 위치 (회원가입 버튼 자리에 있는 창) / 못 찾으면 접속기 기준 위치로 어림"""
        off = getattr(self, "_launch_off", None)
        if not off:
            return None
        ox, oy = off
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                u = ctypes.windll.user32
                h = u.WindowFromPoint(wintypes.POINT(ox + 141, oy + 437))
                h = u.GetAncestor(h, 2) if h else 0          # GA_ROOT
                me = getattr(self, "_new_client_hwnd", None) or getattr(self, "_client_hwnd", None)
                if h and h != me and h not in self._list_lineage_hwnds():
                    r = wintypes.RECT()
                    if u.GetWindowRect(h, ctypes.byref(r)) and 300 < r.right - r.left < 1200:
                        return (r.left, r.top, r.right, r.bottom)
            except Exception:
                pass
        return (ox, oy, ox + 540, oy + 720)

    def _other_lineage_rects(self):
        """이번 새 창을 뺀, 화면에 떠 있는 다른 리니지M 창들의 위치 (ewfw·본캐)"""
        out = []
        if sys.platform != "win32":
            return out
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            me = getattr(self, "_new_client_hwnd", None) or getattr(self, "_client_hwnd", None)
            for h in self._list_lineage_hwnds():
                if h == me or not u.IsWindowVisible(h) or u.IsIconic(h):
                    continue
                r = wintypes.RECT()
                if u.GetWindowRect(h, ctypes.byref(r)) and r.right - r.left > 200 and r.bottom - r.top > 150:
                    out.append((r.left, r.top, r.right, r.bottom))
        except Exception:
            pass
        return out

    def _activate_new_client(self):
        """가운데 큰 게임 창을 맨 앞(활성)으로 → 첫 클릭이 '창 선택'에 먹히지 않게"""
        try:
            self._new_client_hwnd = None
            rr = self._new_client_rect()
            if rr and not getattr(self, "_new_client_hwnd", None):
                # 창 핸들을 못 얻으면 → 그 창 제목줄 빈 곳을 한 번 눌러서 활성화
                self._click(int(rr[0] + (rr[2] - rr[0]) * 0.45), int(rr[1] + 20), 1)
                time.sleep(0.3)
                return
            if rr and getattr(self, "_new_client_hwnd", None):
                import ctypes
                u = ctypes.windll.user32
                h = self._new_client_hwnd
                if u.GetForegroundWindow() != h:
                    u.ShowWindow(h, 9)              # SW_RESTORE
                    u.SetForegroundWindow(h)
                    time.sleep(0.3)
                if u.GetForegroundWindow() != h:     # 윈도우가 막으면 → 제목줄 클릭으로
                    self._click(int(rr[0] + (rr[2] - rr[0]) * 0.45), int(rr[1] + 20), 1)
                    time.sleep(0.3)
        except Exception:
            pass

    def _window_rect_at(self, x, y):
        """그 좌표에 있는 최상위 창의 화면 영역 (왼, 위, 오른, 아래)"""
        if sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            u.WindowFromPoint.restype = wintypes.HWND
            h = u.WindowFromPoint(wintypes.POINT(int(x), int(y)))
            if not h:
                return None
            h = u.GetAncestor(h, 2)          # GA_ROOT
            r = wintypes.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            if r.right - r.left < 200 or r.bottom - r.top < 150:
                return None
            return (r.left, r.top, r.right, r.bottom)
        except Exception:
            return None

    def _paste_text(self, text):
        """한글 등 키보드로 바로 못 치는 글자 → 클립보드에 넣고 Ctrl+V"""
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        k.GlobalAlloc.restype = ctypes.c_void_p
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalLock.argtypes = [ctypes.c_void_p]
        k.GlobalUnlock.argtypes = [ctypes.c_void_p]
        u.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        data = (text + "\0").encode("utf-16-le")
        for _ in range(10):
            if u.OpenClipboard(None):
                break
            time.sleep(0.05)
        try:
            u.EmptyClipboard()
            h = k.GlobalAlloc(0x0002, len(data))
            p = k.GlobalLock(h)
            ctypes.memmove(p, data, len(data))
            k.GlobalUnlock(h)
            u.SetClipboardData(13, h)          # CF_UNICODETEXT
        finally:
            u.CloseClipboard()
        time.sleep(0.1)
        self._tap(keyboard.Key.ctrl, keyboard.KeyCode.from_vk(0x56))   # Ctrl+V
        time.sleep(0.2)

    def _ime_english(self):
        """지금 입력칸의 한/영을 '영문 · 반자'로 강제 (한글·전자로 바뀌어 아이디가 잘못 쳐지는 것 방지)"""
        if sys.platform != "win32":
            return
        try:
            import ctypes.wintypes as wt
            u = ctypes.windll.user32

            class GUITHREADINFO(ctypes.Structure):
                _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND),
                            ("hwndFocus", wt.HWND), ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND),
                            ("hwndMoveSize", wt.HWND), ("hwndCaret", wt.HWND), ("rcCaret", wt.RECT)]
            gi = GUITHREADINFO()
            gi.cbSize = ctypes.sizeof(GUITHREADINFO)
            fg = u.GetForegroundWindow()
            tid = u.GetWindowThreadProcessId(fg, None)
            hw = fg
            if u.GetGUIThreadInfo(tid, ctypes.byref(gi)) and gi.hwndFocus:
                hw = gi.hwndFocus
            imm = ctypes.windll.imm32
            imm.ImmGetDefaultIMEWnd.restype = wt.HWND
            ime = imm.ImmGetDefaultIMEWnd(hw)
            if ime:
                u.SendMessageW(ime, 0x0283, 0x0002, 0)   # WM_IME_CONTROL, IMC_SETCONVERSIONMODE = 영문·반자
                u.SendMessageW(ime, 0x0283, 0x0006, 0)   # IMC_SETOPENSTATUS = 한글 입력 끄기
        except Exception:
            pass

    def _type(self, text, game_keys):
        if sys.platform == "win32" and any(ord(c) > 127 for c in text):
            self._paste_text(text)               # 한글 캐릭터명
            return
        if sys.platform == "win32":
            self._ime_english()
        if not game_keys and sys.platform == "win32":
            # 접속기 아이디·비번 칸: 키를 누르지 않고 붙여넣기 → 한/영·반자/전자 상태와 상관없이 그대로 들어감
            self._paste_text(text)
            return
        if not game_keys or sys.platform != "win32":
            self.kb.type(text)
            return
        # 게임용: 가상 키코드로 한 글자씩 (한/영은 '영문' 상태여야 함)
        for ch in text:
            code = ctypes.windll.user32.VkKeyScanW(ord(ch))
            vk, shift = code & 0xFF, bool(code & 0x100)
            if shift:
                self.kb.press(keyboard.Key.shift)
            k = keyboard.KeyCode.from_vk(vk)
            self.kb.press(k)
            time.sleep(0.02)
            self.kb.release(k)
            if shift:
                self.kb.release(keyboard.Key.shift)
            time.sleep(0.03)

    def _run_step(self, s, templates, cfg, acc):
        t = s["type"]
        if DIST and s.get("only_if") == "create" and getattr(self, "_create", False):
            return "캐릭터 없음 → 건너뜀 (배포판은 Lv80 캐릭터만)"
        if DIST and s.get("only_if") == "lv1" and not getattr(self, "_lv80", False):
            return "Lv80 캐릭터가 아님 → 건너뜀 (배포판은 Lv80 캐릭터만)"
        if s.get("only_if") == "create" and not getattr(self, "_create", False):
            return True          # 캐릭터가 이미 있음 → 캐릭터 만들기 단계 건너뜀
        if s.get("detect_lv80") and getattr(self, "_create", False):
            # 방금 캐릭터를 만들고 입장함 → 캐릭터 선택 화면 없음 → Lv1로 진행
            self._lv80 = False
            _acc = getattr(self, "last_acc", None) or {}
            if _acc.get("id"):
                acc_update(_acc["id"], level=1, touched=True, name=_acc.get("name") or None)
            return True
        if s.get("only_if") == "lv80" and not getattr(self, "_lv80", False):
            return True          # Lv1 계정 → Lv80 전용 단계 건너뜀
        if s.get("only_if") == "lv1" and getattr(self, "_lv80", False):
            return True          # Lv80 계정 → Lv1 전용 단계 건너뜀
        if t == "hud_lv_check":
            # 게임 들어간 뒤 왼쪽 위 초상화의 레벨 숫자가 '80'인지 한 번 더 확인 (캐릭터 선택 화면 판단이 틀렸을 때 대비)
            if getattr(self, "_lv80", False):
                return True          # 이미 Lv80으로 앎 → 기다리지 않고 바로 다음
            if img_exists("규_HUD레벨80.png"):
                _t = imread_gray(img_path("규_HUD레벨80.png"))
                # 노트북은 게임 글자(UI)가 1.25배 → 레벨 숫자 그림도 키워서 찾음
                _K = float(lap_info().get("k", LAP_K)) if LAPTOP and lap_info() else 1.0
                if _K != 1.0:
                    _ts = [cv2.resize(_t, None, fx=_k, fy=_k, interpolation=cv2.INTER_LINEAR) for _k in (_K, _K * 0.97, _K * 1.03)]
                    _ts.append(_t)       # 큰 글자 화면이어도 레벨 숫자는 그대로인 경우
                    _thr = 0.86
                else:
                    _ts, _thr = [_t], 0.93
                _end = time.perf_counter() + float(s.get("timeout", 10))
                found = False
                while time.perf_counter() < _end and not self.stop_flag.is_set():
                    rc = self._new_client_rect()
                    if rc:
                        box = (rc[0], rc[1], rc[0] + int(80 * _K) + 6, rc[1] + int(140 * _K) + 6)
                        if any(find_best_for_window(_tt, _thr, box, None, strict=True)[0] is not None for _tt in _ts):
                            found = True
                            break
                    time.sleep(0.4)
                if found and not getattr(self, "_lv80", False):      # 80이 보일 때만 바꿈 (애니메이션 중이라 안 보일 수도 있어서)
                    self._lv80 = found
                    _acc = getattr(self, "last_acc", None) or {}
                    if _acc.get("id"):
                        _acc["_level"] = 80 if found else 1
                        acc_update(_acc["id"], level=_acc["_level"])
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + "게임 화면 레벨이 80 → Lv80으로 바꿈 (출석·우편·거래)\n")
                    except Exception:
                        pass
            return True
        if s.get("detect_lv80"):
            # 캐릭터 선택 화면에서 'Lv 80 사신' 글자가 보이면 Lv80
            self._lv80 = False
            if img_exists("s2_lv80.png"):
                _t80 = imread_gray(img_path("s2_lv80.png"))
                _t1 = imread_gray(img_path("s2_lv1.png")) if img_exists("s2_lv1.png") else None
                # 'Lv 80' 'Lv 1' 글자만 비교 (뒤의 직업 이름 '사신'은 빼서 마검사·기사 등 다른 직업도 알아봄)
                if _t80 is not None and _t80.shape[1] > int(60 * GS):
                    _t80 = _t80[:, :int(54 * GS)]
                if _t1 is not None and _t1.shape[1] > int(60 * GS):
                    _t1 = _t1[:, :int(54 * GS)]
                _end = time.perf_counter() + 8
                while time.perf_counter() < _end and not self.stop_flag.is_set():
                    # 그림은 1280x720 창에서 딴 것 → 800x450 창(0.625배)에서도 찾음
                    _ks = (1.0, 0.985, 1.015, 0.61, 0.625, 0.64, 0.67, 0.69, 0.71, 0.75, 0.78, 0.48, 0.5, 0.52, 0.55)
                    s80 = max(find_on_screen(_t80 if k == 1.0 else cv2.resize(_t80, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), 0.99)[2]
                              for k in _ks)
                    s1 = max(find_on_screen(_t1 if k == 1.0 else cv2.resize(_t1, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), 0.99)[2]
                             for k in _ks) if _t1 is not None else 0.0
                    # 'Lv 80 사신' / 'Lv 1 사신' 둘 다 대보고 더 잘 맞는 쪽
                    if s80 >= 0.85 and s80 > s1 + 0.05:
                        self._lv80 = True
                        break
                    if s1 >= 0.85 and s1 > s80 + 0.05:
                        break
                    time.sleep(0.3)
            _acc = getattr(self, "last_acc", None) or {}
            if _acc.get("id"):
                _acc["_level"] = 80 if self._lv80 else 1
                acc_update(_acc["id"], level=_acc["_level"], touched=True)     # 접속 성공 → 마지막접속 시각
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + ("Lv80 캐릭터 → 출석·우편함·거래" if self._lv80
                                                          else "Lv1 캐릭터 → 출석·튜토리얼·마무리·거래") + "\n")
            except Exception:
                pass
        if s.get("skip_if_small"):
            # 해상도 바꾸기를 건너뛸지는 ≡ 단계(첫 단계)에서 한 번만 정함
            # (1280x720을 누르는 순간 창이 바로 작아지므로, 저장 단계에서 다시 재면 '이미 작음'으로 잘못 보고 저장을 건너뜀)
            if s.get("image", "").startswith("14a_"):
                # 접속 뒤 새 게임 창이 뜰 때까지 (로딩 30초~1분, 최대 3분) 아무것도 안 누르고 기다림
                end_w = time.perf_counter() + 180
                _lf = imread_gray(img_path("s2_loginfail.png")) if img_exists("s2_loginfail.png") else None
                while self._waiting_new_window(self._new_client_rect()) and time.perf_counter() < end_w:
                    if not self._wait(1.0):
                        return True
                    if _lf is not None and time.perf_counter() > end_w - 175 and find_on_screen(_lf, 0.75)[0] is not None:
                        # 접속기에 '계정 또는 비밀번호가 맞지 않습니다' = 회원가입이 안 됨 (아이디 중복 등)
                        # → 남아 있는 가입 창/알림 닫고 새 아이디로 처음부터
                        for _k in (keyboard.Key.enter, keyboard.Key.esc):
                            self.kb.press(_k)
                            self.kb.release(_k)
                            time.sleep(0.5)
                        return "회원가입 실패 (아이디 중복 등) — 새 아이디로 다시"
                if self._waiting_new_window(self._new_client_rect()):
                    return "접속 뒤 3분 동안 새 게임 창이 안 뜸"
                self._wait(2.0)                     # 창이 막 떴을 때 바로 누르지 않음
                rc = self._new_client_rect()
                if rc:
                    self._res_skip = not res_wrong(rc[2] - rc[0])  # 이미 800x450 크기
                else:
                    self._res_skip = bool(getattr(self, "_small_res", False))
            if getattr(self, "_res_skip", False):
                return True
        if s.get("alt_images"):
            self._small_res = False
        if t in IMAGE_STEPS:
            if s.get("pre_wait"):
                # 앞 단계 클릭이 화면에 반영될 시간 (예: 1280x720 고른 뒤 저장 버튼이 켜질 때까지)
                if not self._wait(float(s["pre_wait"])):
                    return True
            tpl = templates[s["image"]]
            thr = s.get("threshold", 0.85)
            deadline = time.perf_counter() + s.get("timeout", 20)
            best = 0.0
            ox, oy = s.get("offset_x", 0), s.get("offset_y", 0)
            pos = s.get("pos")
            radius = s.get("radius", 120) if pos else 0
            activated_sw = False
            while not self.stop_flag.is_set():
                if self._corner():
                    return True
                rect = self._new_client_rect() if s.get("same_window") else None
                if s.get("same_window") and rect is None and self._waiting_new_window():
                    time.sleep(0.5)      # 새 게임 창이 뜰 때까지 아무것도 안 누름
                    continue
                if s.get("activate_first") and not activated_sw:
                    # 새 게임 창을 먼저 앞으로 (비활성 창은 제목줄 ≡가 흐려서 잘 안 잡힘)
                    activated_sw = True
                    self._new_client_hwnd = None
                    rr = self._new_client_rect()
                    if getattr(self, "_new_client_hwnd", None):
                        self._activate_new_client()
                    elif self._waiting_new_window():
                        activated_sw = False
                        time.sleep(0.5)
                        continue
                    else:
                        rr = self._client_rect_from_screen() or rr
                        if rr:
                            self._click(int(rr[0] + (rr[2] - rr[0]) * 0.45), int(rr[1] + 20), 1)   # 제목줄 빈 곳
                    self._wait(0.5)
                    continue
                if rect:
                    rect = (rect[0] - 10, rect[1] - 10, rect[2] + 10, rect[3] + 10)
                if s.get("same_window"):
                    # 같은 그림이 여러 창에 있으면 → 새 게임 창 안에 있는 것만 (창 안이라 기준 조금 낮춤)
                    thr_sw = min(thr, 0.72)
                    x, y, score = find_best_for_window(tpl, thr_sw, rect, getattr(self, "last_click", None),
                                                       strict=rect is not None)
                    if x is None and not self._waiting_new_window(rect):
                        # Windows가 알려준 창 위치가 어긋났을 때 → 화면에서 직접 찾은 창으로 한 번 더
                        r2 = self._client_rect_from_screen(near=rect) if rect else self._client_rect_from_screen()
                        if r2:
                            r2 = (r2[0] - 10, r2[1] - 10, r2[2] + 10, r2[3] + 10)
                            x, y, score = find_best_for_window(tpl, thr_sw, r2, None, strict=True)
                        if x is None and time.perf_counter() - getattr(self, "_rect_log_t", 0) > 10:
                            self._rect_log_t = time.perf_counter()
                            try:
                                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                    f.write(time.strftime("%H:%M:%S") + f" [{s.get('image')}] 새 게임 창: Windows={rect} 화면={r2} 최고점수={score:.2f}\n")
                            except Exception:
                                pass
                elif radius > 0:
                    # 크로스체크: 녹화 좌표 주변에서만 이미지 확인
                    x, y, score = find_near(tpl, thr, pos[0] - ox, pos[1] - oy, radius)
                else:
                    x, y, score = find_on_screen(tpl, thr)
                    if x is None and s.get("scales"):
                        # 게임 창 크기를 바꿔도 찾도록 여러 크기로
                        for kk in s["scales"]:
                            if kk == 1.0:
                                continue
                            tk = cv2.resize(tpl, None, fx=kk, fy=kk)
                            x, y, sc_ = find_on_screen(tk, thr)
                            score = max(score, sc_)
                            if x is not None:
                                break
                best = max(best, score)
                if x is None and s.get("alt_images"):
                    # 큰 글자가 없으면 작은 글자(이미 1280x720)도 찾아봄
                    for an in s["alt_images"]:
                        at_ = imread_gray(img_path(an)) if img_exists(an) else None
                        if at_ is None:
                            continue
                        for kk in (1.0, 0.97, 1.03, 0.94, 1.06, 1.12, 1.18, 1.25, 1.32):
                            tt = at_ if kk == 1.0 else cv2.resize(at_, None, fx=kk, fy=kk)
                            ax, ay, asc = find_on_screen(tt, 0.65)
                            if ax is not None:
                                x, y = ax - s.get("offset_x", 0), ay - s.get("offset_y", 0)
                                # 원래 크기(1280x720 창)일 때만 해상도 바꾸기 건너뜀
                                # 크게 맞았으면(창이 큼) → 해상도 1280x720으로 바꿔야 함
                                self._small_res = 0.93 <= kk <= 1.07
                                break
                        if x is not None:
                            break
                if x is None and s.get("alt_images"):
                    # 그래도 글자를 못 찾으면: '화면을 터치해 주세요'는 아무 데나 눌러도 됨
                    # → 60초 지나면 가운데 큰 게임 창의 가운데를 4초 간격으로 3번 누르고 다음 단계로
                    waited = time.perf_counter() - (deadline - s.get("timeout", 20))
                    rc = self._new_client_rect() if waited > 45 else None
                    if rc:
                        for _n in range(3):
                            self._click(int((rc[0] + rc[2]) / 2), int(rc[1] + (rc[3] - rc[1]) * 0.2), 1)
                            if not self._wait(4.0):
                                return True
                        return True
                if x is not None:
                    if t == "wait_img":
                        return True
                    if not self._wait(0.2):
                        return True
                    if s.get("activate"):
                        self._activate_new_client()
                    if s.get("image") in LAUNCHER_REF:
                        rx, ry = LAUNCHER_REF[s["image"]]
                        self._launch_off = (int(x - rx), int(y - ry))       # 접속기가 옮겨진 만큼
                    try:
                        with mss.mss() as _sc:
                            _raw = np.array(_sc.grab(_sc.monitors[0]))
                        self._auto_shot(_raw, s.get("memo") or s.get("image", ""), full=True)
                    except Exception:
                        pass
                    self._click(x + s.get("offset_x", 0), y + s.get("offset_y", 0), s.get("clicks", 1))
                    if s.get("close_panel_after"):
                        # 저장 뒤에도 설정판이 남아 있으면 → 3초 뒤 저장 한 번 더 → 그래도 남아 있으면 취소로 닫기
                        # (이미 1280x720이면 저장이 회색이라 안 닫힘)
                        cancel_t = imread_gray(img_path("s1_해상도취소.png")) if img_exists("s1_해상도취소.png") else None
                        closed = cancel_t is None
                        for _try in range(2):
                            end_ = time.perf_counter() + 3.0
                            while time.perf_counter() < end_ and not self.stop_flag.is_set():
                                if find_on_screen(cancel_t, 0.9)[0] is None:
                                    closed = True       # 판이 닫힘 = 저장 성공 → 바로 다음 단계로
                                    break
                                time.sleep(0.3)
                            if closed:
                                break
                            if _try == 0:
                                self._click(x + s.get("offset_x", 0), y + s.get("offset_y", 0), 1)
                        if not closed:
                            self._close_res_panel()
                    if s.get("reclick_gap"):
                        # 한 번에 안 먹는 경우 대비 → 화면 위쪽 20% 지점을 한 번 더 (빈 곳이라 다음 화면에서 눌러도 안전)
                        # (같은 자리를 또 누르면 다음 화면의 요정 같은 클래스가 눌릴 수 있음)
                        if not self._wait(float(s["reclick_gap"])):
                            return True
                        rc = self._new_client_rect()
                        if rc:
                            self._click(int((rc[0] + rc[2]) / 2), int(rc[1] + (rc[3] - rc[1]) * 0.2), 1)
                    return True
                if time.perf_counter() > deadline:
                    if pos and s.get("fallback") and t != "wait_img" and best >= 0.6:
                        # 그 자리가 꽤 비슷함 → 녹화 좌표로 클릭
                        self._click(pos[0], pos[1], s.get("clicks", 1))
                        return True
                    if t == "click_if":
                        return True
                    where = f"녹화 위치 ±{radius}px 안에서 " if radius > 0 else ""
                    return f"'{s.get('memo') or s['image']}' 을(를) {where}{s.get('timeout', 20)}초 안에 못 찾음 " \
                           f"(최고 일치도 {best:.2f})"
                time.sleep(0.1 if radius > 0 else 0.25)
            return True
        if t == "check_error":
            return self._check_error(s, templates)
        if t == "watch":
            return self._run_watch(s, templates)
        if t == "smart":
            if getattr(self, "_place_failed", False):
                # 노트북: 아까 창을 못 옮겼으면(가운데에 떠서 Pp 창을 가림) → 규칙 시작 전에 한 번 더 왼쪽 아래로
                def _lgp(m):
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + m + "\n")
                    except Exception:
                        pass
                self._place_failed = not self._place_new_client(_lgp)
            # 이 계정 게임 글자 크기(왼쪽 위 80으로 잰 것)가 지금 그림(노트북/PC)과 다르면 → 이번 계정만 맞는 쪽 그림으로
            _uk = getattr(self, "_ui80_k", None)
            _prev_lap = LAPTOP
            if DIST and not SMALL and _uk and lap_info():
                _K = float(lap_info().get("k", LAP_K))
                _want = abs(_uk - _K) < abs(_uk - 1.0)
                if _want != LAPTOP:
                    _base = next((st for st in self.steps if st.get("type") == "smart"
                                  and st.get("memo") == s.get("memo")), None)
                    if _base is not None:
                        set_laptop(_want)
                        _st1 = lap_transform_steps([_base]) if _want else [json.loads(json.dumps(_base))]
                        s = test_steps(small_steps(dist_anim_steps(dist_name_steps(dist_drop_steps(_st1)))))[0]
                        templates = dict(templates)
                        for _, _f, _ in step_images(s):
                            if _f and img_exists(_f):
                                templates[_f] = imread_gray(img_path(_f))
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + f"🔁 게임 글자 {_uk:.2f}배 → 이번 계정은 "
                                        + ("노트북(큰 글자)" if _want else "PC(보통 글자)") + " 그림으로 규칙 진행\n")
                        except Exception:
                            pass
            try:
                return self._run_smart(s, templates)
            finally:
                if LAPTOP != _prev_lap:
                    set_laptop(_prev_lap)
        if t == "touch_new":
            def _lg2(m):
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + m + "\n")
                except Exception:
                    pass
            return self._touch_new(s, _lg2)
        if t == "place_client":
            # 해상도 바꾼 뒤: 설정판이 남아 있으면 닫고 → 새 창을 모니터 위쪽 가운데로
            def _lg(m):
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + m + "\n")
                except Exception:
                    pass
            self._close_res_panel()
            ok = self._place_new_client(_lg)
            for _k in range(3):
                # 노트북: 해상도 바꾼 직후엔 창이 아직 움직이는 중이라 못 옮길 때가 있음 → 2초 뒤 다시
                if ok or not self._wait(2.0):
                    break
                ok = self._place_new_client(_lg)
            self._place_failed = not ok
            return True
        if t == "clear":
            self._clear_field(s.get("count", 30))
            return True
        if t == "click_pos" and s.get("until_hud"):
            # 입장 애니메이션 넘기기: 게임 화면(오른쪽 아래 소지품 버튼)이 보일 때까지 1.5초마다 클릭
            # (애니메이션이 늦게 떠도 / 한 번에 안 넘어가도 OK, 이미 게임 화면이면 안 누름)
            _hud = imread_gray(img_path("마_소지품버튼.png")) if img_exists("마_소지품버튼.png") else None
            _end = time.perf_counter() + float(s.get("timeout", 25))
            _n = 0
            _seen_hud = 0
            _lvseen = 0
            _gs0 = GS
            self._ui80_k = None

            def _lgh(m):
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + m + "\n")
                except Exception:
                    pass
            while time.perf_counter() < _end and not self.stop_flag.is_set():
                rc = self._new_client_rect()
                if not rc:
                    time.sleep(0.5)
                    continue
                if GS != _gs0:
                    _gs0 = GS
                    _hud = imread_gray(img_path("마_소지품버튼.png")) if img_exists("마_소지품버튼.png") else None
                if DIST and any(img_exists(n) for n in ("규_NPC버튼_640.png", "규_HUD80_640.png")):
                    # 배포판: NPC 버튼이나 왼쪽 위 '80'이 보이면 = 게임 화면 → 애니메이션 안 누름 (2번 연속 보이면 끝)
                    _gs_t = [imread_gray(img_path(n)) for n in ("규_NPC버튼_640.png", "규_HUD80_640.png") if img_exists(n)]
                    if any(find_best_for_window(_t, 0.82, rc, None, strict=True)[0] is not None
                           for _t in _gs_t if _t is not None):
                        _lvseen += 1
                        if _lvseen >= 2:
                            _seen_hud = time.perf_counter()
                            break
                        time.sleep(0.4)
                        continue
                    _lvseen = 0
                if DIST and img_exists("규_HUD레벨80.png"):
                    # 배포판: 왼쪽 위에 Lv80 레벨이 보이면 = 게임 화면 → 애니메이션 끝 (2번 연속 보이면)
                    _tl = imread_gray(img_path("규_HUD레벨80.png"))
                    _K = float(lap_info().get("k", LAP_K)) if LAPTOP and lap_info() else 1.0
                    _tls = [_tl] + ([cv2.resize(_tl, None, fx=_K, fy=_K)] if _K != 1.0 else [])
                    if SMALL:
                        _tls = [cv2.resize(_t, None, fx=_k, fy=_k) if _k != 1.0 else _t
                                for _t in _tls for _k in (1.0, 0.95, 1.05, 0.9, 1.1)]
                    _bx = (rc[0], rc[1], rc[0] + int(100 * _K) + 6, rc[1] + int(160 * _K) + 6)
                    if any(find_best_for_window(_t, 0.84, _bx, None, strict=True)[0] is not None for _t in _tls):
                        _lvseen += 1
                        if _lvseen >= 2:
                            _seen_hud = time.perf_counter()
                            break
                        time.sleep(0.4)
                        continue
                    _lvseen = 0
                if _hud is not None and any(find_best_for_window(_hh, 0.86 if SMALL else 0.9, rc, None, strict=True)[0] is not None
                                            for _hh in ([_hud] + ([cv2.resize(_hud, None, fx=_k, fy=_k) for _k in (0.95, 1.05, 0.9)]
                                                                  if SMALL else []))):
                    # 게임 화면이 잠깐 보였다가 애니메이션이 시작될 수 있음 → 4초 동안 계속 보여야 끝
                    if not _seen_hud:
                        _seen_hud = time.perf_counter()
                    elif time.perf_counter() - _seen_hud >= float(s.get("stable", 4.0)):
                        break
                    time.sleep(0.4)
                    continue
                _seen_hud = 0
                if _n >= int(s.get("max_clicks", 8)):
                    time.sleep(0.5)
                    continue
                if DIST:
                    # 배포판: 게임 화면이 안 보이면(애니메이션) → 새 창 왼쪽 위(초상화 쪽) 클릭 → 캐릭터 안 움직임
                    _o = self._client_org() if SMALL else None
                    if _o:
                        self._click(_o[0] + 30, _o[1] + 20, 1)        # 640: 게임 화면 왼쪽 위(초상화)
                    else:
                        # 게임 화면(테두리·제목줄 뺀 곳) 맨 왼쪽 위 구석
                        _gx, _gy = rc[0] + 8, rc[1] + 45
                        _hh = getattr(self, "_new_client_hwnd", None)
                        if _hh and sys.platform == "win32":
                            try:
                                import ctypes
                                from ctypes import wintypes
                                _pt = wintypes.POINT(0, 0)
                                if ctypes.windll.user32.ClientToScreen(_hh, ctypes.byref(_pt)) and \
                                        rc[0] <= _pt.x <= rc[0] + 40 and rc[1] <= _pt.y <= rc[1] + 70:
                                    _gx, _gy = _pt.x, _pt.y
                            except Exception:
                                pass
                        # 왼쪽 위 초상화(레벨 숫자 있는 동그라미) 한가운데 → 애니메이션 꺼지고 캐릭터는 안 움직임
                        # (맨 구석(+4,+4)은 안 먹는 PC가 있음)
                        _kw = max(0.6, min(2.5, (rc[2] - rc[0]) / 878.0))
                        self._click(int(_gx + 24 * _kw), int(_gy + 28 * _kw), 1)
                else:
                    # 내 캐릭터 위(게임 화면 한가운데)를 누름 → 애니메이션은 넘어가고 캐릭터는 안 움직임
                    self._click(int(rc[0] + char_center()[0]), int(rc[1] + char_center()[1]), 1)
                _n += 1
                self._wait(1.5)
            if DIST and not SMALL:
                # 이 계정 게임 글자 크기 재기: 오른쪽 위 메뉴(≡) 버튼을 PC 그림·노트북 그림 둘 다 대보고 더 잘 맞는 쪽
                # (왼쪽 위 80 숫자는 글자 크기가 달라도 크기가 같을 때가 있어서 ≡ 로 봄)
                try:
                    _rc8 = self._new_client_rect()
                    _pc = os.path.join(IMG_DIR, "마_메뉴버튼.png")
                    _lp = os.path.join(IMG_DIR_LAP, "마_메뉴버튼.png")
                    if _rc8 is not None and os.path.isfile(_pc) and os.path.isfile(_lp):
                        _bx8 = (_rc8[2] - 220, _rc8[1], _rc8[2], _rc8[1] + 130)
                        _s_pc = find_best_for_window(cv2.imdecode(np.fromfile(_pc, np.uint8), cv2.IMREAD_GRAYSCALE),
                                                     0.5, _bx8, None, strict=True)[2]
                        _s_lp = find_best_for_window(cv2.imdecode(np.fromfile(_lp, np.uint8), cv2.IMREAD_GRAYSCALE),
                                                     0.5, _bx8, None, strict=True)[2]
                        if max(_s_pc, _s_lp) >= 0.85 and abs(_s_pc - _s_lp) >= 0.08:
                            self._ui80_k = LAP_K if _s_lp > _s_pc else 1.0
                except Exception:
                    pass
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + (f"(게임 글자 {self._ui80_k:.2f}배) " if self._ui80_k else "")
                            + f"입장 애니메이션 넘기기: {_n}번 클릭 → "
                            + (("NPC 버튼·Lv80 보임 → 게임 화면" if _lvseen >= 2 else "게임 화면 유지 확인") if _seen_hud
                               else "시간 다 됨 (다음으로)") + "\n")
            except Exception:
                pass
            return True
        if t == "click_pos":
            if s.get("rel"):
                # 게임 창 기준 위치 (창이 어디에 떠도 같은 곳) — 창을 못 찾으면 원래 좌표
                rc = self._new_client_rect()
                if rc:
                    if "애니메이션" in s.get("memo", ""):
                        # 입장 애니메이션 넘기기 → 내 캐릭터 위(한가운데) → 캐릭터 안 움직임
                        self._click(int(rc[0] + char_center()[0]), int(rc[1] + char_center()[1]), s.get("clicks", 1))
                    else:
                        self._click(int(rc[0] + (rc[2] - rc[0]) * s["rel"][0]),
                                    int(rc[1] + (rc[3] - rc[1]) * s["rel"][1]), s.get("clicks", 1))
                    return True
                if not s.get("x") and not s.get("y"):
                    return True        # 게임 창을 못 찾음 + 대신 누를 좌표도 없음 → 그냥 넘어감 (화면 구석 클릭 방지)
            if pos_missing(s):
                return f"'{s.get('memo')}' 좌표가 없습니다 (F4로 지정)"
            dx, dy = getattr(self, "_launch_off", (0, 0)) if s.get("launcher_rel") else (0, 0)
            if s.get("snap_before"):
                self._ensure_prev_closed()                             # 지난 계정 창이 아직 남아 있으면 확실히 끄기
                self._pre_hwnds = self._list_lineage_hwnds()          # 접속 전 이미 떠 있던 창들 기억
                self._client_hwnd = None
            self._click(int(s["x"]) + dx, int(s["y"]) + dy, s.get("clicks", 1))
            return True
        if t == "type_id":
            self._type(acc["id"], cfg["game_keys"])
        elif t == "type_pw":
            self._type(acc["pw"], cfg["game_keys"])
        elif t == "type_name":
            self._type(acc["name"], cfg["game_keys"])
        elif t == "type_text":
            self._type(s.get("text", ""), cfg["game_keys"])
        elif t == "key":
            keys = parse_key_combo(s["key"])
            for k in keys:
                self.kb.press(k)
                time.sleep(0.03)
            for k in reversed(keys):
                self.kb.release(k)
                time.sleep(0.03)
        elif t == "sleep":
            self._wait(s.get("seconds", 1))
        return True

    def _tap(self, *keys):
        for k in keys:
            self.kb.press(k)
            time.sleep(0.02)
        for k in reversed(keys):
            self.kb.release(k)
            time.sleep(0.02)

    def _clear_field(self, count):
        """칸에 남은 기록 전체 삭제: 전체선택+삭제 후, 끝으로 가서 백스페이스 / 앞으로 가서 Delete"""
        K = keyboard.Key
        self._tap(K.ctrl_l, keyboard.KeyCode.from_vk(0x41) if sys.platform == "win32"
                  else keyboard.KeyCode.from_char("a"))
        self._tap(K.delete)
        self._tap(K.end)
        for _ in range(count):
            if self.stop_flag.is_set():
                return
            self._tap(K.backspace)
        self._tap(K.home)
        for _ in range(4):
            self._tap(K.delete)

    @staticmethod
    def _match(sp, tpl, frame):
        """통장 이름 그림이면: 찾은 이름 바로 오른쪽에 글자가 더 붙어 있으면(예: 통장 '덕후' ↔ 부캐 '덕후48') 그건 다른 캐릭터
        → 그 자리를 지우고 다시 찾음 (최대 5번). 그 밖의 그림은 그대로"""
        if not (DIST and str(sp.get("image", "")) in RECV_NAME_IMGS) or sp.get("win") == "B" \
                or len(frame) < 4 or "raw" not in frame[3]:
            return ImageMacroApp._match_raw(sp, tpl, frame)
        h0, w0 = tpl.shape[:2]
        fr = frame
        for _try in range(5):
            p = ImageMacroApp._match_raw(sp, tpl, fr)
            if p is None:
                return None
            # 실제로 맞은 크기(큰 글자 화면은 1.25배 등)로 이름 폭을 잡아야 '뒤에 글자 더 있음'을 바르게 봄
            # (원래 크기로 재면 진짜 통장 '덕후'의 뒷글자를 '덕후xx'의 꼬리로 착각해서 통장을 건너뜀)
            w, h = w0, h0
            try:
                gx0, gy0 = p[0] - frame[1], p[1] - frame[2]
                best = -1.0
                for _k in sorted(set([1.0] + [float(v) for v in (sp.get("scales") or [])])):
                    tw, th = max(4, int(w0 * _k)), max(4, int(h0 * _k))
                    x0_, y0_ = gx0 - tw // 2 - 3, gy0 - th // 2 - 3
                    if x0_ < 0 or y0_ < 0:
                        continue
                    roi = frame[0][y0_:y0_ + th + 6, x0_:x0_ + tw + 6]
                    if roi.shape[0] < th or roi.shape[1] < tw:
                        continue
                    t_ = tpl if _k == 1.0 else cv2.resize(tpl, (tw, th))
                    v_ = float(cv2.minMaxLoc(cv2.matchTemplate(roi, t_, cv2.TM_CCOEFF_NORMED))[1])
                    if v_ > best:
                        best, w, h = v_, tw, th
            except Exception:
                w, h = w0, h0
            if not _name_has_tail(frame[3]["raw"], p[0] - frame[1], p[1] - frame[2], w, h):
                return p
            # 이 자리는 이름이 더 긴 캐릭터 → 지우고 다시
            gx, gy = p[0] - frame[1], p[1] - frame[2]
            x0, y0, x1, y1 = max(0, gx - w // 2 - 2), max(0, gy - h // 2 - 2), gx + w - w // 2 + 2, gy + h - h // 2 + 2
            ex = dict(fr[3])
            for k_ in ("bluemask", "deepmask", "bgr"):
                if k_ in ex and ex[k_] is not None:
                    ex[k_] = ex[k_].copy()
                    ex[k_][y0:y1, x0:x1] = 0
            g2 = fr[0].copy()
            g2[y0:y1, x0:x1] = 0
            fr = (g2, fr[1], fr[2], ex) + tuple(fr[4:])
        return None

    @staticmethod
    def _match_raw(sp, tpl, frame):
        """한 번 찍은 화면(frame)에서 찾기. 찾으면 (x, y) = 이미지 중심, 못 찾으면 None"""
        if sp.get("win") == "B" and len(frame) > 3 and frame[3].get("getB"):
            # 두 번째 창(받는 캐릭터): 게임 창(A) 바깥 화면에서 찾기
            extra = frame[3]
            if "B" not in extra:
                extra["B"] = extra["getB"]()
            frame = extra["B"]
        gray, left, top = frame[0], frame[1], frame[2]
        if sp.get("color") and len(frame) > 3:
            # 색까지 비교 (AUTO 켜짐/꺼짐처럼 모양은 같고 색만 다른 것)
            ctpl = load_color_tpl(sp.get("image", ""))
            if ctpl is not None:
                extra = frame[3]
                if "bgr" not in extra:
                    extra["bgr"] = np.ascontiguousarray(extra["raw"][:, :, :3])
                gray, tpl = extra["bgr"], ctpl
        if sp.get("blue_text") and len(frame) > 3:
            # 하늘색 이름 글자(ewfw)만 뽑아서 비교 → 뒤 배경(건물·풀)이 달라도 찾음
            ctpl = load_color_tpl(sp.get("image", ""))
            if ctpl is not None:
                extra = frame[3]
                if "bluemask" not in extra:
                    extra["bluemask"] = _blue_text_mask(np.ascontiguousarray(extra["raw"][:, :, :3]))
                gray, tpl = extra["bluemask"], _blue_text_mask(ctpl)
        if sp.get("deep_blue") and len(frame) > 3:
            # 진한 파란 이름(배포판 통장)만 뽑아서 비교
            ctpl = load_color_tpl(sp.get("image", ""))
            if ctpl is not None:
                extra = frame[3]
                if "deepmask" not in extra:
                    extra["deepmask"] = _deep_blue_mask(np.ascontiguousarray(extra["raw"][:, :, :3]))
                gray, tpl = extra["deepmask"], _deep_blue_mask(ctpl)
        H, W = gray.shape[:2]
        h, w = tpl.shape[:2]
        _thr = float(sp.get("threshold", 0.8))
        _nat = SMALL and img_path(str(sp.get("image", ""))).endswith("_640.png")
        _small = SMALL and game_img(str(sp.get("image", "")))
        if _small and not sp.get("_fix640"):
            # 640: 줄인 그림이라 살짝 덜 똑같음 (640에서 직접 딴 그림은 조금만 덜 엄하게 — 다른 PC는 살짝 다르게 나옴)
            _thr = max(0.72, _thr - (0.03 if _nat else 0.05))
        x0, y0, x1, y1 = 0, 0, W, H
        if sp.get("pos") and sp.get("radius", 0) > 0:
            cx, cy = sp["pos"][0] - left, sp["pos"][1] - top
            r = sp["radius"]
            x0, y0 = max(0, int(cx - w // 2 - r)), max(0, int(cy - h // 2 - r))
            x1, y1 = min(W, int(cx + w - w // 2 + r)), min(H, int(cy + h - h // 2 + r))
        if sp.get("area") and len(frame) > 3 and frame[3].get("scene_org") is not None:
            # 게임 창 안의 정해진 부분에서만 찾기 (장면 사진 좌표 기준)
            ox, oy = frame[3]["scene_org"]
            ax0, ay0, ax1, ay1 = sp["area"]
            x0, y0 = max(x0, ax0 + ox), max(y0, ay0 + oy)
            x1, y1 = min(x1, ax1 + ox), min(y1, ay1 + oy)
        if x1 - x0 < w or y1 - y0 < h:
            return None
        if sp.get("mask") and len(frame) > 3 and frame[3].get("scene_org") is not None:
            # 찾지 않을 부분(예: 채팅 글자 칸)을 지우고 찾기
            ox, oy = frame[3]["scene_org"]
            gray = gray.copy()
            for mx0, my0, mx1, my1 in sp["mask"]:
                gray[max(0, my0 + oy):max(0, my1 + oy), max(0, mx0 + ox):max(0, mx1 + ox)] = 0
        if sp.get("scales"):
            # 크기가 바뀐 창 대비: 여러 배율로 찾아서 가장 잘 맞는 것
            best = None
            _scl = list(sp["scales"])
            if UI_K["k"] != 1.0:     # 큰 UI PC: 통장 창 팝업도 크게 나옴
                _scl += [UI_K["k"] * f for f in (1.0, 0.97, 1.03, 1.06)]
            _pairs = [(tpl, sc) for sc in _scl]
            if SMALL and UI_K["k"] != 1.0:
                _nm = str(sp.get("image", ""))
                _bt = _big_tpl(_nm)                       # 큰 UI PC에서 직접 딴 그림
                if _bt is not None:
                    _pairs = [(_bt, f) for f in (1.0, 0.97, 1.03)] + _pairs
                _al = _alt_small_tpl(_nm) if img_path(_nm).endswith("_640.png") else None
                if _al is not None:                        # 원래(800) 그림 × 큰 배율
                    _pairs += [(_al, UI_K["k"] * f) for f in (1.0, 0.97, 1.03)]
            _gs = gray[y0:y1, x0:x1]
            for _base, sc in _pairs:
                if _base is None or _base.ndim != _gs.ndim or _base.dtype != _gs.dtype:
                    continue
                t2 = _base if sc == 1 else cv2.resize(_base, None, fx=sc, fy=sc,
                                                        interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LINEAR)
                h2, w2 = t2.shape[:2]
                if x1 - x0 < w2 or y1 - y0 < h2:
                    continue
                try:
                    r2 = cv2.matchTemplate(_gs, t2, cv2.TM_CCOEFF_NORMED)
                except Exception:
                    continue
                _, mv2, _, lc2 = cv2.minMaxLoc(r2)
                if best is None or mv2 > best[0]:
                    best = (mv2, lc2, h2, w2)
            if best is None or best[0] < _thr:
                return None
            _, loc, h, w = best
            if sp.get("min_bright"):
                g0 = gray[y0 + loc[1]:y0 + loc[1] + h, x0 + loc[0]:x0 + loc[0] + w]
                if float(g0.mean()) < float(sp["min_bright"]):
                    return None
            return left + x0 + loc[0] + w // 2, top + y0 + loc[1] + h // 2
        res = cv2.matchTemplate(gray[y0:y1, x0:x1], tpl, cv2.TM_CCOEFF_NORMED)
        _, maxv, _, loc = cv2.minMaxLoc(res)
        if _small and maxv < _thr:
            # 640x360: 줄인 그림 크기가 실제 화면과 조금 다를 수 있음 → 살짝 작게·크게도 찾아봄
            # 640에서 딴 그림이 이 PC에선 안 맞으면 → 원래 그림(0.8배)으로도 찾아봄
            _c = _SMALL_SC.get(sp.get("image"))
            _cands = [(tpl, [_c] if _c else [], (0.97, 1.03, 0.95, 1.05) if _nat else
                       (0.97, 1.03, 0.95, 1.05, 0.92, 1.08, 0.9, 1.1))]
            if _nat:
                _alt = _alt_small_tpl(str(sp.get("image", "")))
                if _alt is not None:
                    _cands.append((_alt, [], (1.0, 0.97, 1.03, 0.95, 1.05, 0.92, 1.08, 0.9, 1.1)))
            _k = UI_K["k"]
            _bt = _big_tpl(str(sp.get("image", ""))) if not (sp.get("color") or sp.get("blue_text") or sp.get("deep_blue")) else None
            if _bt is not None:   # 큰 UI PC에서 딴 그림 → 큰 UI면 먼저, 아니면 맨 뒤
                _cands = ([(_bt, [], (1.0, 0.97, 1.03))] + _cands) if _k != 1.0 else (_cands + [(_bt, [], (1.0, 0.97, 1.03))])
            if _k != 1.0 and sp.get("win") != "B":
                # 이 PC는 게임 안 UI가 크게 나옴 → 그 배율부터 먼저
                _kc = [(tpl, [], (_k, _k * 0.97, _k * 1.03, _k * 0.94, _k * 1.06))]
                if _nat and _cands[-1][0] is not tpl:
                    _kc.append((_cands[-1][0], [], (_k, _k * 0.97, _k * 1.03)))
                _cands = [(tpl, [_c] if _c else [], ())] + _kc + [(b, [], m) for b, cs, m in _cands]
            _tries = [(b, sc) for b, cs, more in _cands for sc in list(cs) + list(more)]
            _gs = gray[y0:y1, x0:x1]
            for _base, sc in _tries:
                if _base is None or _base.ndim != _gs.ndim or _base.dtype != _gs.dtype:
                    continue        # 색 그림·글자 모양 그림 등 비교 방식이 다른 것은 건너뜀
                t2 = cv2.resize(_base, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LINEAR)
                h2, w2 = t2.shape[:2]
                if x1 - x0 < w2 or y1 - y0 < h2 or h2 < 6 or w2 < 6:
                    continue
                try:
                    _, mv2, _, lc2 = cv2.minMaxLoc(cv2.matchTemplate(_gs, t2, cv2.TM_CCOEFF_NORMED))
                except Exception:
                    continue
                if mv2 > maxv:
                    maxv, loc, h, w, tpl = mv2, lc2, h2, w2, t2
                    if mv2 >= _thr:
                        _SMALL_SC[sp.get("image")] = sc      # 이 그림은 이 배율이 맞음 → 다음엔 먼저
                        break
        if maxv < _thr and EXTRA_SCALES and sp.get("image") in EXTRA_SCALE_IMAGES and not (
                sp.get("tint") or sp.get("min_bright") or sp.get("color") or sp.get("blue_text") or sp.get("deep_blue")
                or sp.get("win") == "B"):
            # 노트북용: 크게 나온 화면(메뉴판 등) → 1.25배 그림으로 다시 (위치가 달라지니 '찾는 부분' 제한 없이)
            fx0, fy0, fx1, fy1 = 0, 0, W, H
            if sp.get("pos") and sp.get("radius", 0) > 0:
                fx0, fy0, fx1, fy1 = x0, y0, x1, y1
            for sc in EXTRA_SCALES:
                t2 = cv2.resize(tpl, None, fx=sc, fy=sc, interpolation=cv2.INTER_LINEAR)
                h2, w2 = t2.shape[:2]
                if fx1 - fx0 < w2 or fy1 - fy0 < h2:
                    continue
                r2 = cv2.matchTemplate(gray[fy0:fy1, fx0:fx1], t2, cv2.TM_CCOEFF_NORMED)
                _, mv2, _, lc2 = cv2.minMaxLoc(r2)
                if mv2 >= _thr:
                    return left + fx0 + lc2[0] + w2 // 2, top + fy0 + lc2[1] + h2 // 2
        if maxv >= _thr and sp.get("min_bright"):
            # 버튼이 켜져 있는지 (밝기) — 꺼진 버튼은 모양이 같아도 어두움
            bx, by = x0 + loc[0], y0 + loc[1]
            g0 = frame[0][by:by + h, bx:bx + w]
            if float(g0.mean()) < float(sp["min_bright"]):
                return None
        if maxv >= _thr:
            tint = sp.get("tint")
            if tint and len(frame) > 3:
                # 찾은 자리의 밝은 부분이 주황색인지 (AUTO 켜짐) / 회색인지 (꺼짐)
                bx, by = x0 + loc[0], y0 + loc[1]
                box = frame[3]["raw"][by:by + h, bx:bx + w, :3].reshape(-1, 3).astype(np.int32)
                lum = box.sum(1)
                bright = box[lum >= np.percentile(lum, 80)]
                orange = float((bright[:, 2] - bright[:, 0]).mean()) >= float(sp.get("tint_cut", 55))
                if (tint == "orange") != orange:
                    return None
            if sp.get("red_area") and len(frame) > 3:
                # 아이콘 옆 빨간 점(알림) 있는지 확인: [x0, y0, x1, y1, 있어야함(True/False)]
                rx0, ry0, rx1, ry1, want = sp["red_area"][:5]
                soft = len(sp["red_area"]) > 5
                mx, my = x0 + loc[0] + w // 2, y0 + loc[1] + h // 2
                raw_ = frame[3]["raw"]
                reg = raw_[max(0, my + ry0):max(0, my + ry1), max(0, mx + rx0):max(0, mx + rx1), :3].astype(np.int32)
                if soft:      # 어둡게 덮여도 '빨간 기운'만 보면 됨
                    red = int(((reg[:, :, 2] > 80) & (reg[:, :, 2] > reg[:, :, 1] * 1.8)
                               & (reg[:, :, 2] > reg[:, :, 0] * 1.8)).sum()) if reg.size else 0
                else:
                    red = int(((reg[:, :, 2] > 170) & (reg[:, :, 1] < 90) & (reg[:, :, 0] < 90)).sum()) if reg.size else 0
                if (red >= 6) != bool(want):
                    return None
            return left + x0 + loc[0] + w // 2, top + y0 + loc[1] + h // 2
        return None

    def _run_watch(self, s, templates):
        """규칙 반복: 화면을 한 번 찍고, 위에서부터 조건이 맞는 첫 규칙을 실행"""
        rules = [r for r in (norm_rule(r) for r in s.get("rules", [])) if rule_ready(r, templates)]
        end_tpl = templates.get(s.get("end_image", "")) if s.get("end_image") else None
        start = last_fire = time.perf_counter()
        last_used = [0.0] * len(rules)
        tries = [0] * len(rules)

        def walk_point(r):
            if r["fallback_at"]:
                return r["fallback_at"]
            if r["fallback_use_walk"] and r["when"]:
                for o in rules:
                    if o is not r and o["use_click_at"] and o["click_at"] and o["when"] \
                            and o["when"]["image"] == r["when"]["image"]:
                        return o["click_at"]
            return None
        count = 0
        max_sec = float(s.get("max_minutes", 30)) * 60
        idle = float(s.get("idle_seconds", 90))
        sct = mss.mss()
        try:
            while not self.stop_flag.is_set():
                if self._corner():
                    return True
                now = time.perf_counter()
                if now - start > max_sec:
                    return True
                mon = sct.monitors[0]
                raw = np.array(sct.grab(mon))
                frame = (cv2.cvtColor(raw, cv2.COLOR_BGRA2GRAY), mon["left"], mon["top"], {"raw": raw})
                cache = {}

                def seen(sp):
                    key = (sp["image"], tuple(sp["pos"]) if sp.get("pos") else None, sp.get("radius", 0),
                           sp.get("threshold", 0.8), bool(sp.get("color")), sp.get("tint", ""), bool(sp.get("blue_text")),
                           sp.get("win", ""), tuple(sp.get("area") or ()), sp.get("min_bright", 0),
                           tuple(sp.get("red_area") or ()), tuple(sp.get("scales") or ()),
                           str(sp.get("mask") or ""))
                    if key not in cache:
                        if sp["image"] not in templates:      # 규칙 목록에 없던 그림(같이 보여야 하는 그림 등)
                            templates[sp["image"]] = imread_gray(img_path(sp["image"])) if img_exists(sp["image"]) else None
                        if templates[sp["image"]] is None:
                            cache[key] = None
                            return None
                        cache[key] = self._match(sp, templates[sp["image"]], frame)
                    return cache[key]

                if end_tpl is not None and self._match(spec(s["end_image"], 0.85), end_tpl, frame):
                    return True
                fired = False
                for i, r in enumerate(rules):
                    if now - last_used[i] < r["cooldown"]:
                        continue
                    p = None
                    if r["when"]:
                        p = seen(r["when"])
                        if p is None:
                            continue
                    if any(seen(u) is not None for u in r["unless"]):
                        continue
                    # 할 일 정하기
                    if r["target"]:
                        t = seen(r["target"])
                        if t is None:
                            continue
                        cx, cy = t[0] + r["target"]["offset_x"], t[1] + r["target"]["offset_y"]
                    elif r["use_click_at"] and r["click_at"]:
                        cx, cy = r["click_at"]
                    elif r.get("hold_key"):
                        cx = cy = None
                    elif p is not None:
                        cx, cy = p[0] + r["when"]["offset_x"], p[1] + r["when"]["offset_y"]
                    else:
                        continue
                    # 여러 번 눌러도 진행이 안 되면 → 조금 이동했다가 다시 시도
                    wp = walk_point(r) if r["max_tries"] > 0 else None
                    if wp and tries[i] >= r["max_tries"]:
                        self.ui(lambda m=r["memo"], n=tries[i]: self.set_status(
                            f"▶ '{m}' {n}번 눌러도 안 됨 → 이동 후 다시 시도", "#fdcb6e"))
                        for _ in range(int(r["fallback_times"])):
                            self._click(int(wp[0]), int(wp[1]), 1)
                            if not self._wait(0.8):
                                return True
                        self._wait(1.0)
                        tries[i] = 0
                        last_used[i] = last_fire = time.perf_counter()
                        fired = True
                        break
                    for k in range(len(tries)):
                        if k != i:
                            tries[k] = 0      # 다른 규칙이 실행됨 = 진행됨
                    tries[i] += 1
                    if cx is not None:
                        self._click(int(cx), int(cy), r["clicks"])
                    if r.get("hold_key") and self._keys_ok():
                        keys = parse_key_combo(r["hold_key"])
                        for k in keys:
                            self.kb.press(k)
                        self._wait(float(r.get("hold_sec", 1.0)))
                        for k in reversed(keys):
                            self.kb.release(k)
                    count += 1
                    last_used[i] = last_fire = time.perf_counter()
                    el = int(last_fire - start)
                    self.ui(lambda m=r["memo"], c=count, el=el: self.set_status(
                        f"▶ 규칙 반복 {el // 60}분{el % 60:02d}초 · '{m}' (총 {c}번)  (F8 정지)", "#74b9ff"))
                    if r["finish"]:
                        return True
                    fired = True
                    self._wait(float(s.get("after_click", 0.8)))
                    break
                if not fired:
                    if now - last_fire > idle:
                        return f"규칙 반복: {int(idle)}초 동안 맞는 규칙이 없어서 멈춤 (총 {count}번 실행)"
                    time.sleep(0.15)
            return True
        finally:
            sct.close()

    def _check_error(self, s, templates):
        """성공 표시가 뜨면 True, 에러가 뜨면 'retry', 둘 다 안 뜨면 실패 문자열"""
        thr = s.get("threshold", 0.85)
        err_tpl = templates[s["image"]]
        ok_tpl = templates[s["ok_image"]]
        deadline = time.perf_counter() + s.get("timeout", 20)
        fixed_res = False

        def fos(t, thr_):
            # in_new_window: 새 게임 창 안에서만 찾음 (본캐·ewfw 창의 비슷한 그림을 안 누르게)
            if not s.get("in_new_window"):
                return find_on_screen(t, thr_)
            rc = self._new_client_rect()
            if not rc:
                return None, None, 0.0
            return find_best_for_window(t, thr_, (rc[0] - 5, rc[1] - 5, rc[2] + 5, rc[3] + 5), None, strict=True)
        placed = not s.get("fix_res")
        last_place = 0.0
        place_tries = 0
        _pre_end = time.perf_counter() + 25
        while not self.stop_flag.is_set():
            if self._corner():
                return True
            too_big = None
            if not placed and place_tries < 3 and time.perf_counter() - last_place > 2.0:
                # '화면을 터치해 주세요' 누르기 전에: 새 창을 먼저 (해상도 맞추고) 왼쪽 아래 자리로
                last_place = time.perf_counter()
                place_tries += 1
                rc0 = self._new_client_rect()
                if rc0 is None and DIST:
                    place_tries -= 1          # 새 창을 아직 못 잡음 → 횟수로 안 셈 (잡을 때까지)
                if rc0 and s.get("fix_res") and not fixed_res and DIST:
                    # 배포판: 새 창은 크기와 상관없이 무조건 해상도 800x450으로 한 번 맞춤
                    fixed_res = True
                    def _lg1(m):
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + m + "\n")
                        except Exception:
                            pass
                    try:
                        # 새 창이 다른 모니터(배율이 다를 수 있음)에 떴으면 → 먼저 게임 모니터로 옮긴 뒤 해상도 바꾸기
                        with mss.mss() as _sc:
                            _mons = _sc.monitors[1:]
                        _gm = self._game_monitor(_mons) if len(_mons) > 1 else None
                        _cx, _cy = (rc0[0] + rc0[2]) / 2, (rc0[1] + rc0[3]) / 2
                        if _gm and not (_gm["left"] <= _cx < _gm["left"] + _gm["width"]
                                        and _gm["top"] <= _cy < _gm["top"] + _gm["height"]):
                            _lg1("새 게임 창이 다른 모니터에 뜸 → 먼저 게임 모니터로 옮기고 해상도 바꾸기")
                            self._place_new_client(_lg1)
                            time.sleep(1.0)
                            rc0 = self._new_client_rect() or rc0
                    except Exception:
                        pass
                    _lg1(f"새 게임 창 → 해상도 {res_name()}으로 맞추기 (지금 창 가로 {rc0[2] - rc0[0]})")
                    for _ft in range(2):
                        ok_ = self._ensure_1280(_lg1, force=True)
                        self._close_res_panel()
                        rc0 = self._new_client_rect()
                        if ok_ and rc0 and not res_wrong(rc0[2] - rc0[0]):
                            break
                        _lg1(f"  → 아직 {res_name()} 아님 (창 가로 {rc0[2] - rc0[0] if rc0 else '?'}) → 한 번 더")
                if rc0 and (not res_wrong(rc0[2] - rc0[0]) or (DIST and rc0[2] - rc0[0] < 1000)):
                    def _lg0(m):
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + m + "\n")
                        except Exception:
                            pass
                    placed = bool(self._place_new_client(_lg0)) or placed
                    if placed:
                        self._wait(0.8)
                        continue
            if s.get("max_width"):
                # 새 게임 창이 800x450보다 큼(해상도가 다른 계정) → 해상도를 800x450으로 바꿔 보고, 그래도 크면 에러
                rc_ = self._new_client_rect()
                if rc_ and (res_wrong(rc_[2] - rc_[0]) if SMALL else
                            (rc_[2] - rc_[0] > min(int(s["max_width"]), RES_FIX_W) or rc_[2] - rc_[0] < RES_MIN_W)):
                    if s.get("fix_res") and not fixed_res:
                        fixed_res = True
                        def _lg(m):
                            try:
                                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                    f.write(time.strftime("%H:%M:%S ") + m + "\n")
                            except Exception:
                                pass
                        _lg(f"게임 창 크기가 800x450이 아님 (가로 {rc_[2] - rc_[0]}) → 800x450으로 바꾸기")
                        self._ensure_1280(_lg)
                        self._close_res_panel()
                        placed = bool(self._place_new_client(_lg)) or placed
                        deadline = time.perf_counter() + s.get("timeout", 20)
                        continue
                    if rc_[2] - rc_[0] > s["max_width"]:
                        too_big = rc_          # 아주 큼(1280 등) → 해상도 실패로 봄 / 조금 큰 건 그대로 진행
            if DIST and s.get("fix_res") and not (fixed_res and placed) and time.perf_counter() < _pre_end:
                # 배포판: 해상도 바꾸기·창 옮기기를 먼저 끝낸 뒤에 '화면 터치' (최대 25초 기다림)
                time.sleep(0.3)
                continue
            touch_retry = False
            oks = [] if too_big else [ok_tpl] + [templates.get(n) if templates.get(n) is not None else
                              (imread_gray(img_path(n)) if img_exists(n) else None) for n in s.get("ok_more", [])]
            for kk, base in [(kk, b) for b in oks if b is not None for kk in (s.get("ok_scales") or [1.0])]:
                ot = base if kk == 1.0 else cv2.resize(base, None, fx=kk, fy=kk)
                ox, oy, _o = fos(ot, thr)
                if ox is not None:
                    if s.get("click_ok"):
                        self._wait(0.3)
                        ox2, oy2, _o2 = fos(ot, thr)
                        if ox2 is None:
                            continue                 # 잠깐 뒤 사라짐 → 다시 확인
                        self._activate_new_client()
                        # 터치가 안 먹으면(창 활성화에 먹힘 등) '화면을 터치해 주세요'가 사라질 때까지 다시 누름
                        # (사라졌는지는 화면 전체에서 확인 — 창 위치가 바뀌어 창 안 찾기가 빗나가도 속지 않게)
                        def _still():
                            if fos(ot, thr)[0] is not None:
                                return True
                            return find_on_screen(ot, max(thr, 0.75))[0] is not None
                        gone = False
                        for _tt in range(6):
                            self._click(ox2, oy2, 1)      # 찾은 그 자리 클릭 (화면 터치)
                            try:
                                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                    f.write(time.strftime("%H:%M:%S ") + f"화면 터치 {_tt + 1}번째 ({ox2}, {oy2})\n")
                            except Exception:
                                pass
                            for _w in range(8):
                                if not self._wait(0.5):
                                    return True
                                if not _still():
                                    gone = True
                                    break
                            if gone:
                                break
                            p3 = fos(ot, thr)
                            if p3[0] is None:
                                p3 = find_on_screen(ot, max(thr, 0.75))
                            if p3[0] is not None:
                                ox2, oy2 = p3[0], p3[1]
                            self._activate_new_client()
                        if not gone:
                            touch_retry = True   # 아직 '화면을 터치해 주세요' → 넘어가지 말고 처음부터 다시 확인
                            break
                        self._wait(0.8 if DIST else 1.5)   # 터치 뒤 캐릭터 선택 화면이 뜰 때까지 잠깐
                    return True
            if touch_retry:
                if time.perf_counter() > deadline:
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + "⛔ '화면을 터치해 주세요'를 계속 눌러도 안 넘어감 → 이 게임 창 닫고 다음 계정\n")
                    except Exception:
                        pass
                    if s.get("close_client"):
                        self._close_new_client()
                    return "retry"
                continue
            x = ey = None
            k, best = 1.0, -1.0
            if too_big:
                x, ey, best = too_big[0], too_big[1], 1.0
            for kk in ([] if too_big else (s.get("err_scales") or [1.0])):     # 여러 크기 중 가장 잘 맞는 것
                et = err_tpl if kk == 1.0 else cv2.resize(err_tpl, None, fx=kk, fy=kk)
                xx, yy, sc = fos(et, s.get("err_threshold", thr))
                if xx is not None and sc > best:
                    x, ey, k, best = xx, yy, kk, sc
            s.pop("_err_hit", None)
            # 추가 에러 그림 (예: 창이 커서 작은 글자가 크게 보임) — [그림, 크기] 목록
            for en, kk in (s.get("err_more") or []):
                if x is not None or too_big or not img_exists(en):
                    break
                et = imread_gray(img_path(en))
                et = cv2.resize(et, None, fx=kk, fy=kk) if kk != 1.0 else et
                xx, yy, sc = fos(et, s.get("err_threshold", thr))
                if xx is not None:
                    x, ey, k = xx, yy, kk
                    s["_err_hit"] = en
            if x is not None:
                if s.get("on_error_create"):
                    # 캐릭터 없음 → 시나리오1처럼 사신 만들고 이름 정해서 진행 (Lv1 순서)
                    self._create = True
                    self._lv80 = False
                    _acc = getattr(self, "last_acc", None)
                    if _acc is not None and not _acc.get("name"):
                        _acc["name"] = gen_name(getattr(self, "_name_len_cfg", 8))
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + "캐릭터 없음 → 사신 만들기 → 출석·튜토리얼·마무리·거래\n")
                    except Exception:
                        pass
                    return True
                if s.get("on_error") == "next_account":
                    if s.get("close_client"):
                        self._close_new_client()
                    elif s.get("close_dx") is not None:
                        # 게임 창 X 누르고 '게임을 종료하시겠습니까?' → 확인
                        self._wait(0.5)
                        self._click(int(x + s["close_dx"] * k), int(ey + s["close_dy"] * k), 1)
                        q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
                        end = time.perf_counter() + 8
                        while q is not None and time.perf_counter() < end and not self.stop_flag.is_set():
                            qx, qy, _s = find_on_screen(q, 0.85)
                            if qx is not None:
                                self._wait(0.4)
                                self._click(qx + 88, qy + 80, 1)
                                break
                            time.sleep(0.3)
                        self._wait(4.0)
                    else:
                        self._wait(1.0)      # 창은 그대로 두고 (엔터 X) 다음 계정으로
                    return "retry"
                if s.get("field_dy") is not None:
                    # 에러 문구 아래 이름 칸을 바로 눌러서 지우고 다시 입력 (창은 안 닫음)
                    self._wait(0.3)
                    self._click(int(x + s.get("field_dx", 0) * k), int(ey + s["field_dy"] * k), 1)
                    self._wait(0.3)
                    s["_clicked_field"] = True
                    return "retry"
                # 에러창 닫기: 닫기 버튼 이미지가 있으면 클릭, 없으면 엔터
                dis = templates.get(s.get("dismiss_image", ""))
                closed = False
                if dis is not None:
                    end = time.perf_counter() + 5
                    while time.perf_counter() < end and not self.stop_flag.is_set():
                        dx, dy, _ = fos(dis, thr)
                        if dx is not None:
                            self._wait(0.2)
                            self._click(dx, dy, 1)
                            closed = True
                            break
                        time.sleep(0.25)
                if not closed:
                    self.kb.press(keyboard.Key.enter)
                    self.kb.release(keyboard.Key.enter)
                self._wait(1.0)
                return "retry"
            if time.perf_counter() > deadline:
                if s.get("timeout_ok"):
                    return True
                if s.get("timeout_retry"):
                    # 성공도 아는 에러도 아님 → 뜬 창 닫고(엔터) 이름 다시 입력
                    self.kb.press(keyboard.Key.enter)
                    self.kb.release(keyboard.Key.enter)
                    self._wait(1.0)
                    return "retry"             # 결과 문구를 못 봤어도 그냥 진행 (다음 단계가 확인)
                if s.get("on_error") == "next_account":
                    s["_timeout"] = True
                    return "retry"          # 밤새 돌 때 멈추지 않고 다음 계정으로
                return f"'{s.get('memo')}': {s.get('timeout', 20)}초 동안 성공/에러 둘 다 안 보임"
            time.sleep(0.25)
        return True

    def _ensure_800_rect(self, rect_fn, log=None):
        """rect_fn()이 돌려주는 창이 크면(가로 1000 이상) ≡ → 게임 해상도 → 800x450 → 저장"""
        old = self._new_client_rect
        try:
            self._new_client_rect = rect_fn
            return self._ensure_1280(log)
        finally:
            self._new_client_rect = old

    def _win_rect(self, h):
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            if ctypes.windll.user32.GetWindowRect(h, ctypes.byref(r)):
                return (r.left, r.top, r.right, r.bottom)
        except Exception:
            pass
        return None

    def _win_title(self, h):
        try:
            import ctypes
            u = ctypes.windll.user32
            n = u.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            return b.value
        except Exception:
            return ""

    def _move_win(self, h, x, y):
        """창을 (x, y)로 옮김: 먼저 Windows 명령으로, 안 되면 제목줄을 끌어서"""
        try:
            import ctypes
            u = ctypes.windll.user32
            u.ShowWindow(h, 9)                                   # 최소화돼 있으면 되살림
            u.SetWindowPos(h, 0, int(x), int(y), 0, 0, 0x0001 | 0x0004)   # NOSIZE | NOZORDER
            time.sleep(0.4)
            r = self._win_rect(h)
            if r and abs(r[0] - x) <= 30 and abs(r[1] - y) <= 30:
                return True             # 창 테두리 그림자 등으로 몇 칸 어긋나는 건 OK
            if r:                                                 # 끌어서 옮기기
                sx, sy = int(r[0] + (r[2] - r[0]) * 0.45), int(r[1] + 18)
                self.ms.position = (sx, sy)
                time.sleep(0.15)
                self.ms.press(mouse.Button.left)
                steps = 20
                for i in range(1, steps + 1):
                    self.ms.position = (int(sx + (x - r[0]) * i / steps), int(sy + (y - r[1]) * i / steps))
                    time.sleep(0.02)
                self.ms.release(mouse.Button.left)
                time.sleep(0.4)
                r = self._win_rect(h)
                return bool(r) and abs(r[0] - x) <= 30 and abs(r[1] - y) <= 30
        except Exception:
            pass
        return False

    def _game_monitor(self, mons, recv_h=None):
        """게임을 돌릴 모니터: [화면세팅]에서 정한 모니터 → 통장(받는 캐릭터) 창이 있는 모니터 (없으면 None)"""
        if not recv_h:
            try:
                v = open(os.path.join(BASE_DIR, "게임모니터.txt"), encoding="utf-8").read().strip().split(",")
                gx, gy = int(v[0]) + 10, int(v[1]) + 10
                m = next((m for m in mons if m["left"] <= gx < m["left"] + m["width"]
                          and m["top"] <= gy < m["top"] + m["height"]), None)
                if m:
                    return m
            except Exception:
                pass
        try:
            pt = None
            if recv_h:
                r = self._win_rect(recv_h)
                if r:
                    pt = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
            if pt is None:
                v = open(os.path.join(BASE_DIR, "받는창위치.txt"), encoding="utf-8").read().strip().split(",")
                pt = (int(v[0]) + 200, int(v[1]) + 100)
            return next((m for m in mons if m["left"] <= pt[0] < m["left"] + m["width"]
                         and m["top"] <= pt[1] < m["top"] + m["height"]), None)
        except Exception:
            return None

    def layout_setup(self):
        """[화면 세팅] 받는 캐릭터 창 → 왼쪽 위, 본캐('악몽') 창 → 오른쪽 아래, 접속기 → 오른쪽 위,
        큰 창은 800x450으로 줄임. 새 게임 창 자리는 실행할 때 매크로가 알아서 옮김."""
        if self.running:
            return
        if sys.platform != "win32":
            self.set_status("화면 세팅은 윈도우에서만 됩니다", "#ff7675")
            return
        self.running = True
        self.stop_flag.clear()
        self.set_status("🖥 화면 세팅 중… (마우스 건드리지 마세요, F8 = 멈춤)", "#ffeaa7")

        def work():
            msgs = []
            L = msgs.append
            try:
                import ctypes
                u = ctypes.windll.user32
                try:
                    dpi = u.GetDpiForSystem()
                except Exception:
                    dpi = 96
                if dpi != 96:
                    L(f"⚠ 윈도우 배율이 {round(dpi / 96 * 100)}% 예요 → 매크로 폴더의 화면배율100.bat 실행 후 로그아웃(재부팅)하세요 (설정에 100%로 보여도 로그아웃 전엔 예전 배율이 남음)")
                with mss.mss() as sc:
                    mons = sc.monitors[1:]
                prim = next((m for m in mons if m["left"] <= 0 < m["left"] + m["width"]
                             and m["top"] <= 0 < m["top"] + m["height"]), mons[0])

                def _gamelike(h):
                    r = self._win_rect(h)        # 게임 창은 가로가 더 김 (접속기는 세로로 김)
                    return bool(r) and (r[2] - r[0]) > (r[3] - r[1]) and (r[2] - r[0]) >= 600
                wins = [h for h in self._list_lineage_hwnds() if u.IsWindowVisible(h) and _gamelike(h)]
                mains = [h for h in wins if "악몽" in self._win_title(h)]
                recvs = [h for h in wins if h not in mains]
                if not recvs:
                    L("❌ 받는 캐릭터 창(리니지M)이 안 보여요 → 받는 캐릭터로 게임을 먼저 켜주세요")
                if len(recvs) > 1:
                    L(f"⚠ 리니지M 창이 {len(recvs)}개 떠 있어요 → 받는 캐릭터 창 하나만 남기고 꺼주세요 (제일 왼쪽 위 창을 받는 창으로 씀)")
                    recvs.sort(key=lambda h: (self._win_rect(h) or (9999, 9999))[0] + (self._win_rect(h) or (9999, 9999))[1])
                todo = [("받는 캐릭터", recvs[0])] if recvs else []
                todo += [("본캐", h) for h in mains[:1]]
                set_small(res_small())
                # 모니터가 여러 개면 → 통장 창이 있는 모니터에 세팅 (없으면 주 모니터)
                gm = (self._game_monitor(mons, recvs[0]) if recvs else None) or prim
                ml, mt, mw, mh = gm["left"], gm["top"], gm["width"], gm["height"]
                wb = self._work_bottom(ml + mw // 2, mt + mh // 2) or (mt + mh - 48)
                try:
                    # 이 모니터를 기억 → 새 게임 창도 항상 이 모니터로 옮김
                    with open(os.path.join(BASE_DIR, "게임모니터.txt"), "w", encoding="utf-8") as f:
                        f.write(f"{ml},{mt},{mw},{mh}")
                except Exception:
                    pass
                if len(mons) > 1:
                    L(f"모니터 {len(mons)}개 → 통장 창이 있는 모니터({mw}x{mh})에 세팅" if gm is not prim
                      else f"모니터 {len(mons)}개 → 주 모니터({mw}x{mh})에 세팅 (다른 모니터에서 하려면 통장 창을 그 모니터로 옮기고 다시)")
                # 1) 해상도 800x450
                for nm, h in todo:
                    if self.stop_flag.is_set():
                        break
                    r = self._win_rect(h)
                    if r and nm == "본캐" and SMALL:
                        L(f"본캐 창은 크기 그대로 (가로 {r[2] - r[0]})")
                    elif r and res_wrong(r[2] - r[0]):
                        L(f"{nm} 창 크기가 다름 (가로 {r[2] - r[0]}) → {res_name()}으로 바꿈")
                        u.ShowWindow(h, 9)
                        try:
                            u.SetForegroundWindow(h)
                        except Exception:
                            pass
                        time.sleep(0.5)
                        ok = self._ensure_800_rect(lambda hh=h: self._win_rect(hh), log=lambda m: None)
                        L(f"  → {'완료' if ok else f'실패 (손으로 ≡ → 게임 해상도 → {res_name()} 해주세요)'}")
                    elif r:
                        L(f"{nm} 창 크기 OK (가로 {r[2] - r[0]})")
                # 2) 자리 옮기기
                for nm, h in todo:
                    if self.stop_flag.is_set():
                        break
                    r = self._win_rect(h)
                    if not r:
                        continue
                    W, H = r[2] - r[0], r[3] - r[1]
                    if nm == "받는 캐릭터":
                        x, y = ml, mt
                        where = "왼쪽 위"
                    else:
                        x, y = ml + mw - W, max(mt, wb - H)
                        where = "오른쪽 아래"
                    ok = self._move_win(h, x, y)
                    L(f"{nm} 창 → {where} {'✔' if ok else '✖ (손으로 옮겨주세요)'}")
                # 3) 접속기 → 오른쪽 위
                lp = None
                for n, (rx, ry) in LAUNCHER_REF.items():
                    if img_exists(n):
                        x0, y0, _ = find_on_screen(imread_gray(img_path(n)), 0.85)
                        if x0 is not None:
                            lp = (x0, y0)
                            break
                if lp:
                    from ctypes import wintypes
                    hw = u.WindowFromPoint(wintypes.POINT(int(lp[0]), int(lp[1])))
                    hw = u.GetAncestor(hw, 2) if hw else 0
                    r = self._win_rect(hw) if hw else None
                    if r and r[2] - r[0] < 1200:
                        ok = self._move_win(hw, ml + mw - (r[2] - r[0]), mt)
                        L(f"접속기 → 오른쪽 위 {'✔' if ok else '✖ (손으로 옮겨주세요)'}")
                else:
                    L("⚠ 접속기를 못 찾았어요 → 접속기를 켜고 로그인 화면(ID·PW 칸)이 보이게 해주세요")
                L("새 게임 창은 실행(F10)하면 매크로가 " +
                  "왼쪽 아래 (겹치면 안 겹치는 자리)" +
                  "로 옮겨요")
            except Exception as e:
                L(f"❌ 화면 세팅 오류: {e}")
            finally:
                self.running = False
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    for m in msgs:
                        f.write(time.strftime("%H:%M:%S ") + "[화면 세팅] " + m + "\n")
            except Exception:
                pass
            bad = any(m.startswith(("❌", "⚠")) or "✖" in m for m in msgs)

            def show():
                self.set_status("🖥 화면 세팅 끝" + (" — 확인할 것 있음" if bad else " — 이제 F10으로 실행"),
                                "#ff7675" if bad else "#55efc4")
                messagebox.showinfo("화면 세팅", "\n".join(msgs) + ("\n\n이제 [▶ 실행 (F10)] 누르면 됩니다." if not bad else ""))
            self.ui(show)
        threading.Thread(target=work, daemon=True).start()

    def _move_to_game_monitor(self, log=None):
        """새 게임 창이 통장 있는 모니터가 아닌 곳(배율이 다를 수 있음)에 있으면 → 크기 상관없이 게임 모니터 왼쪽 위로 옮김"""
        if not DIST or sys.platform != "win32":
            return False
        try:
            rc = self._new_client_rect()
            h = getattr(self, "_new_client_hwnd", None)
            if not rc or not h:
                return False
            with mss.mss() as sc:
                mons = sc.monitors[1:]
            if len(mons) < 2:
                return False
            gm = self._game_monitor(mons)
            if not gm:
                return False
            cx, cy = (rc[0] + rc[2]) / 2, (rc[1] + rc[3]) / 2
            if gm["left"] <= cx < gm["left"] + gm["width"] and gm["top"] <= cy < gm["top"] + gm["height"]:
                return False
            import ctypes
            ctypes.windll.user32.SetWindowPos(h, 0, int(gm["left"] + 20), int(gm["top"] + 20), 0, 0, 0x0001 | 0x0004)
            time.sleep(1.0)
            if log:
                log("새 게임 창이 다른 모니터에 있음 → 해상도 바꾸기 전에 게임 모니터로 옮김")
            return True
        except Exception:
            return False

    def _ensure_1280(self, log=None, force=False):
        """새 게임 창이 1280x720보다 크면 직접 해상도를 바꿈:
        (판이 열려 있으면 바로) ≡ → 게임 해상도 → 1280x720 → 3초 → 저장 → 판 닫힐 때까지 확인"""
        def L(m):
            if log:
                log(m)
        self._move_to_game_monitor(log)        # 배율이 다른 모니터에선 ≡ 를 못 찾음 → 먼저 게임 모니터로
        def tpl(n):
            return imread_gray(img_path(n)) if img_exists(n) else None
        T = {k: tpl(n) for k, n in (("menu", "14a_메뉴.png"), ("res", "14b_게임해상도.png"),
                                     ("r1280", "14c_640x360.png" if SMALL and img_exists("14c_640x360.png") else
                                      "14c_800x450.png" if img_exists("14c_800x450.png") else "14c_1280x720.png"),
                                     ("save", "14d_저장.png"),
                                     ("cancel", "s1_해상도취소.png"))}
        if any(v is None for v in T.values()):
            return False

        def wait_find(t, thr=0.85, sec=6.0, rect=None):
            end = time.perf_counter() + sec
            while time.perf_counter() < end and not self.stop_flag.is_set():
                if rect:
                    x, y, _ = find_best_for_window(t, 0.72, rect, None, strict=True)
                else:
                    x, y, _ = find_on_screen(t, thr)
                    if x is None:
                        # 창 크기에 따라 설정판 글자 크기가 다를 수 있음 → 여러 크기로
                        # (창이 크면 설정판도 크게 나옴 → 1.5배·2배·2.4배까지)
                        for _k in (0.8, 1.1, 1.25, 0.9, 1.4, 1.6, 1.8, 2.0, 2.2, 2.4, 0.7):
                            x, y, _ = find_on_screen(cv2.resize(t, None, fx=_k, fy=_k), min(thr, 0.82))
                            if x is not None:
                                break
                if x is not None:
                    return x, y
                time.sleep(0.3)
            return None
        for attempt in range(3):
            try:
                _h = getattr(self, "_new_client_hwnd", None) or getattr(self, "_client_hwnd", None)
                if _h and sys.platform == "win32":
                    _u = ctypes.windll.user32
                    _rt = _u.GetAncestor(_h, 2) or _h
                    if _u.IsZoomed(_rt):
                        L("  → 게임 창이 최대화돼 있음 → 원래 크기로 되돌림")
                        _u.ShowWindow(_rt, 9)        # SW_RESTORE
                        time.sleep(0.8)
            except Exception:
                pass
            rc = self._new_client_rect()
            if not rc:
                L("해상도 바꾸기: 새 게임 창을 못 찾음")
                return False
            if not res_wrong(rc[2] - rc[0]) and not (force and attempt == 0):
                return True
            if find_on_screen(T["cancel"], 0.9)[0] is None:          # 판이 닫혀 있으면 ≡부터
                L(f"해상도 바꾸기 {attempt + 1}번째: ≡ → 게임 해상도")
                self._click(int(rc[0] + (rc[2] - rc[0]) * 0.45), int(rc[1] + 20), 1)   # 창 활성화(제목줄)
                time.sleep(0.5)
                p = wait_find(T["menu"], rect=(rc[0] - 10, rc[1] - 10, rc[2] + 10, rc[3] + 10))
                if not p:
                    # 모니터 배율이 달라 제목줄 ≡ 가 크게/작게 보일 수 있음 → 여러 크기로 한 번 더
                    for _k in (1.25, 1.5, 0.8, 1.1, 1.75, 2.0):
                        _t = cv2.resize(T["menu"], None, fx=_k, fy=_k)
                        _x, _y, _ = find_best_for_window(_t, 0.72, (rc[0] - 10, rc[1] - 10, rc[2] + 10, rc[1] + 90),
                                                         None, strict=True)
                        if _x is not None:
                            p = (_x, _y)
                            break
                if not p:
                    L("  → 제목줄 ≡ 를 못 찾음 (다시)")
                    self._move_to_game_monitor(log)
                    continue
                self._click(*p, 1)
                p = wait_find(T["res"])
                if not p:
                    L("  → '게임 해상도' 메뉴를 못 찾음 (다시)")
                    self._close_res_panel()
                    continue
                self._click(*p, 1)
            p = wait_find(T["r1280"])
            if not p:
                L(f"  → '{res_name()}' 칸을 못 찾음 (다시)")
                self._close_res_panel()
                continue
            self._click(*p, 1)
            L(f"{res_name()} 선택 → 3초 뒤 저장 (저장이 없으면 그냥 넘어감)")
            if not self._wait(3.0):
                return False
            p = wait_find(T["save"])
            if p:
                self._click(*p, 1)
            end = time.perf_counter() + 6
            while time.perf_counter() < end and find_on_screen(T["cancel"], 0.9)[0] is not None:
                time.sleep(0.3)
            time.sleep(2.0)                                           # 창 크기 바뀔 시간
            rc = self._new_client_rect()
            if rc and not res_wrong(rc[2] - rc[0]):
                L(f"  → 해상도 {res_name()} 됨 (창 가로 {rc[2] - rc[0]})")
                return True
        rc = self._new_client_rect()
        return bool(rc) and not res_wrong(rc[2] - rc[0])

    def _place_new_client(self, log=None):
        """해상도 800x450으로 줄어든 새 게임 창을 '그 모니터 왼쪽 아래'로 옮김 (겹치면 안 겹치는 다른 자리)
        (사용자가 손으로 하던 것처럼 제목줄을 잡고 끌어서 옮김)"""
        log = log or (lambda m: None)
        try:
            self._activate_new_client()
            time.sleep(0.5)
        except Exception:
            pass
        rc = self._new_client_rect()
        if not rc:
            log("창 옮기기: 새 게임 창을 못 찾음 → 그대로 진행")
            return False
        if not getattr(self, "_new_client_hwnd", None) and not getattr(self, "_place_test", False):
            # Windows 창 목록으로 '이번 새 창'을 확실히 못 잡으면 안 옮김 (ewfw·본캐 창을 끌면 안 되니까)
            log("창 옮기기: 새 창을 확실히 못 잡음 → 안 옮기고 진행")
            return False
        L, T, R, B = rc
        W = R - L
        if W >= 1000:
            log(f"창 옮기기: 창이 아직 큼 (가로 {W}) → 안 옮김")
            return False
        try:
            with mss.mss() as sc:
                mons = sc.monitors[1:]
        except Exception:
            return False
        cx, cy = (L + R) / 2, (T + B) / 2
        # 통장 창이 있는 모니터로 (모니터 여러 개일 때 새 창이 다른 모니터에 떠도)
        mon = self._game_monitor(mons) if len(mons) > 1 else None
        if mon is None and len(mons) > 1:
            # 기억한 모니터가 없으면 → 다른 리니지M 창(통장)이 있는 모니터
            for o in self._other_lineage_rects():
                ox, oy = (o[0] + o[2]) / 2, (o[1] + o[3]) / 2
                mon = next((m for m in mons if m["left"] <= ox < m["left"] + m["width"]
                            and m["top"] <= oy < m["top"] + m["height"]), None)
                if mon:
                    break
        if mon is not None and len(mons) > 1 and not (mon["left"] <= cx < mon["left"] + mon["width"]
                                                      and mon["top"] <= cy < mon["top"] + mon["height"]):
            log(f"창 옮기기: 새 창이 다른 모니터에 뜸 → 게임 모니터({mon['width']}x{mon['height']})로")
        if mon is None:
            mon = next((m for m in mons if m["left"] <= cx < m["left"] + m["width"]
                        and m["top"] <= cy < m["top"] + m["height"]), None)
        if mon is None:
            mon = min(mons, key=lambda m: (m["left"] + m["width"] / 2 - cx) ** 2 + (m["top"] + m["height"] / 2 - cy) ** 2)
        H = B - T
        # 창 테두리 그림자·살짝 걸치는 정도(30칸)는 겹친 걸로 안 봄 → 지금 집(큰 모니터) 배치는 그대로
        if True:      # 데스크탑·노트북 모두: 다른 리니지M 창·접속기와 안 겹치게
            _obs = self._other_lineage_rects()
            _lr = self._launcher_rect()
            if _lr:
                _obs.append(_lr)          # 접속기도 피함 (접속기가 항상 맨 위라 게임 창을 가림)
            others = [(o[0] + 30, o[1] + 30, o[2] - 30, o[3] - 30) for o in _obs]

        def ov(x, y):
            return sum(max(0, min(x + W, o[2]) - max(x, o[0])) * max(0, min(y + H, o[3]) - max(y, o[1]))
                       for o in others)
        ml, mt, mw, mh = mon["left"], mon["top"], mon["width"], mon["height"]
        # 아래쪽은 '작업표시줄 위'까지만 (작업표시줄에 가리면 아래 버튼을 못 누름)
        wb = self._work_bottom(ml + mw // 2, mt + mh // 2) or (mt + mh - 48)
        Hs = max(H, 510)                       # 창 테두리·제목줄까지 넉넉히
        by = max(mt, wb - Hs - 6)
        cands = [("위쪽 가운데", ml + (mw - W) // 2, mt), ("위쪽 오른쪽", ml + mw - W, mt),
                 ("위쪽 왼쪽", ml, mt), ("아래쪽 가운데", ml + (mw - W) // 2, by),
                 ("아래쪽 오른쪽", ml + mw - W, by), ("아래쪽 왼쪽", ml, by)]
        # 왼쪽 아래가 1순위 (겹치면 그때만 다른 자리) — 데스크탑도 같음
        cands.sort(key=lambda c: c[0] != "아래쪽 왼쪽")
        if DIST:
            # 배포판: 게임 모니터 왼쪽 아래로 고정 (다른 창과 겹쳐도 그 자리)
            cands = cands[:1]
            others = []
            if res_small():
                # 640: 모니터 맨 위 가운데(12시)에 붙이고, 위쪽의 다른 리니지M 창(통장 등)과 겹치면 그 오른쪽 옆으로
                tops = [o for o in self._other_lineage_rects()
                        if o[1] < mt + H - 30 and o[3] > mt + 30 and o[2] > ml and o[0] < ml + mw]
                x = ml + (mw - W) // 2
                for _ in range(6):
                    hit = [o for o in tops if x < o[2] - 10 and x + W > o[0] + 10]
                    if not hit:
                        break
                    x = int(max(o[2] for o in hit)) + 8
                if x + W > ml + mw:
                    # 오른쪽에 안 들어가면 → 왼쪽으로 붙여 봄
                    x = ml + (mw - W) // 2
                    for _ in range(6):
                        hit = [o for o in tops if x < o[2] - 10 and x + W > o[0] + 10]
                        if not hit:
                            break
                        x = int(min(o[0] for o in hit)) - 8 - W
                    x = max(ml, min(x, ml + mw - W))
                cands = [("위쪽 가운데 (통장 창과 안 겹치게)", x, mt)]
            elif newwin_spot() == "통장옆":
                # 설정 '새 창: 통장 옆' → 모니터 위쪽, 통장 창 오른쪽 바로 옆 (안 들어가면 왼쪽 아래)
                try:
                    pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                                     encoding="utf-8").read().strip().split(","))[:2]
                    rr = next((o for o in self._other_lineage_rects()
                               if abs(o[0] - pos[0]) <= 25 and abs(o[1] - pos[1]) <= 25), None)
                except Exception:
                    rr = None
                if rr is None:
                    # 기억한 자리가 바뀌었으면 → 이 모니터의 다른 리니지M 창 중 640 크기(통장)·없으면 제일 왼쪽 위 창
                    _os = [o for o in self._other_lineage_rects()
                           if ml <= (o[0] + o[2]) / 2 < ml + mw and mt <= (o[1] + o[3]) / 2 < mt + mh]
                    _sm = [o for o in _os if o[2] - o[0] < 740]
                    rr = min(_sm or _os, key=lambda o: (o[1], o[0])) if (_sm or _os) else None
                if rr and int(rr[2]) + 8 + W <= ml + mw:
                    cands = [("위쪽 (통장 창 오른쪽 옆)", int(rr[2]) + 8, mt)]
                elif res_small():
                    # 640: 통장 옆에 안 들어가도 무조건 모니터 위쪽 (오른쪽 끝)
                    cands = [("위쪽 오른쪽", ml + mw - W, mt)]
        # 다른 리니지M 창(ewfw·본캐)과 안 겹치는 자리 중 첫 번째 (화면이 작은 노트북용) / 다 겹치면 제일 덜 겹치는 곳
        free = [c for c in cands if ov(c[1], c[2]) == 0]
        where, tx, ty = free[0] if free else min(cands, key=lambda c: ov(c[1], c[2]))
        if others and not free:
            log("창 옮기기: 화면이 작아서 어디로 가도 다른 리니지M 창과 겹침 → 제일 덜 겹치는 곳으로")
        if abs(L - tx) <= 30 and abs(T - ty) <= 30:
            log(f"창 옮기기: 이미 {where}에 있음")
            return True
        # 1) Windows 명령으로 바로 옮기기 (끌기보다 확실함)
        _h = getattr(self, "_new_client_hwnd", None)
        if _h and sys.platform == "win32":
            try:
                import ctypes
                _wr = self._win_rect(_h)
                if _wr:
                    ctypes.windll.user32.SetWindowPos(_h, 0, int(_wr[0] + tx - L), int(_wr[1] + ty - T), 0, 0,
                                                      0x0001 | 0x0004)      # NOSIZE | NOZORDER
                    time.sleep(0.6)
                    rc2 = self._new_client_rect()
                    if rc2 and abs(rc2[0] - tx) <= 30 and abs(rc2[1] - ty) <= 30:
                        log(f"창 옮기기: {where}로 옮김 ({rc2[0]},{rc2[1]})")
                        return True
                    if rc2:
                        L, T, R, B = rc2
            except Exception:
                pass
        # 2) 안 되면 제목줄을 잡고 끌기
        for _try in range(2):
            gx, gy = L + int(W * 0.4), T + 18          # 제목줄 빈 곳 (리니지M 글자와 ≡ 사이)
            self.ms.position = (gx, gy)
            time.sleep(0.2)
            self.ms.press(mouse.Button.left)
            time.sleep(0.3)
            dx, dy = tx - L, ty - T
            for k in range(1, 21):
                self.ms.position = (gx + dx * k // 20, gy + dy * k // 20)
                time.sleep(0.02)
            time.sleep(0.3)
            self.ms.release(mouse.Button.left)
            time.sleep(1.0)
            rc2 = self._new_client_rect()
            if not rc2:
                break
            L, T, R, B = rc2
            if abs(L - tx) <= 30 and abs(T - ty) <= 30:
                log(f"창 옮기기: {where}로 옮김 ({L},{T})")
                return True
        log("창 옮기기: 다 못 옮김 → 그대로 진행")
        return False

    def _close_res_panel(self):
        """에뮬레이터 '게임 해상도' 설정판이 열려 있으면 [취소]로 닫기
        (이미 1280x720이면 [저장]이 비활성이라 판이 안 닫히고 오른쪽 ewfw 창을 가림)"""
        if not img_exists("s1_해상도취소.png"):
            return False
        t = imread_gray(img_path("s1_해상도취소.png"))
        x, y, _s = find_on_screen(t, 0.9)
        if x is None:
            return False
        # 먼저 [저장]을 눌러봄 (1280x720을 골라 놓고 저장만 안 된 경우 → 취소하면 해상도가 원래대로 돌아감)
        if img_exists("14d_저장.png"):
            sx, sy, _ = find_on_screen(imread_gray(img_path("14d_저장.png")), 0.85)
            if sx is not None:
                self._click(sx, sy, 1)
                end = time.perf_counter() + 4
                while time.perf_counter() < end:
                    time.sleep(0.3)
                    if find_on_screen(t, 0.9)[0] is None:
                        time.sleep(1.5)
                        return True
        x, y, _s = find_on_screen(t, 0.9)
        if x is not None:
            self._click(x, y, 1)               # 저장이 안 되면(이미 같은 해상도) 취소로 닫기
            time.sleep(0.8)
        return True

    def _auto_shot(self, raw, memo, full=False):
        """자동 장면 저장: 매크로가 뭔가 누를 때마다 그 순간 화면을 '장면캡처_자동' 폴더에 저장 (최근 3000장만 보관)"""
        if raw is None or not getattr(self, "_auto_cap", False):
            return
        try:
            d = os.path.join(BASE_DIR, "장면캡처_자동")
            os.makedirs(d, exist_ok=True)
            self._shot_n = getattr(self, "_shot_n", 0) + 1
            if self._shot_n % 200 == 1:
                fs = sorted(os.listdir(d))
                for f in fs[:max(0, len(fs) - 3000)]:
                    try:
                        os.remove(os.path.join(d, f))
                    except Exception:
                        pass
            img = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR) if raw.ndim == 3 and raw.shape[2] == 4 else raw
            if full:
                rc = self._new_client_rect()
                if rc:
                    with mss.mss() as sc:
                        m0 = sc.monitors[0]
                    l, t = max(0, rc[0] - m0["left"]), max(0, rc[1] - m0["top"])
                    img = img[t:rc[3] - m0["top"], l:rc[2] - m0["left"]]
            acc = getattr(self, "last_acc", None) or {}
            name = re.sub(r'[\\/:*?"<>|\s]+', "_", f"{time.strftime('%m%d_%H%M%S')}_{self._shot_n:05d}_{acc.get('id', '')}_{memo}")[:90]
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
            if ok:
                buf.tofile(os.path.join(d, name + ".jpg"))
        except Exception:
            pass

    def _save_stuck(self, frame, memo, log_path):
        """막힌 순간 화면 + 실행기록 마지막 부분을 '막힘기록' 폴더에 저장"""
        try:
            d = os.path.join(BASE_DIR, "막힘기록")
            os.makedirs(d, exist_ok=True)
            stamp = time.strftime("%m%d_%H%M%S")
            acc = getattr(self, "last_acc", None) or {}
            name = re.sub(r'[\\/:*?"<>|]', "_", f"{stamp}_{acc.get('id', '')}_{memo}")[:80]
            raw = frame[3].get("raw")
            if raw is not None:
                ok, buf = cv2.imencode(".png", cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR))
                if ok:
                    buf.tofile(os.path.join(d, name + ".png"))
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="ignore") as f:
                    tail = f.readlines()[-60:]
                with open(os.path.join(d, name + ".txt"), "w", encoding="utf-8") as f:
                    f.writelines(tail)
        except Exception:
            pass

    def _close_new_client(self):
        """모니터 가운데에 뜬 새 게임 창 하나만 닫기 (구석에 줄여둔 본캐·ewfw 창은 안 건드림)"""
        closed = False
        self._new_client_hwnd = None
        rect = self._new_client_rect()
        h = getattr(self, "_new_client_hwnd", None)
        if h and self._is_receiver_hwnd(h):
            self._srv_log("🛡 끄려던 창이 통장 창 자리 → 안 끔")
            self._new_client_hwnd = None
            return False
        if rect and h and sys.platform == "win32" and self._is_hung(h):
            self._srv_log("🧹 이번 계정 창이 '응답 없음' → 강제 종료")
            self._kill_hwnd(h)
            self._wait(3.0)
            return True
        if rect and h and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)     # WM_CLOSE
            closed = True
        elif rect and sys.platform != "win32":
            self._click(int(rect[2] - 75), int(rect[1] + 21), 1)   # 그 창 제목줄의 X
            closed = True
        if not closed:
            return False        # 이번 계정 창을 확실히 못 잡음 → 아무 창도 안 끔 (ewfw·본캐 보호)
        q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
        end = time.perf_counter() + 8
        while q is not None and time.perf_counter() < end and not self.stop_flag.is_set():
            qx, qy, _s = find_on_screen(q, 0.85)
            if qx is not None:
                self._wait(0.4)
                self._click(qx + 88, qy + 80, 1)
                break
            time.sleep(0.3)
        self._wait(4.0)
        try:
            if h and sys.platform == "win32" and __import__("ctypes").windll.user32.IsWindow(h):
                self._srv_log("🧹 이번 계정 창이 안 꺼짐 → 강제 종료")
                self._kill_hwnd(h)
                self._wait(2.0)
        except Exception:
            pass
        return closed

    def _is_hung(self, h):
        """창이 '응답 없음' 상태인지 (서버 강제 종료 뒤 게임이 멈춘 경우)"""
        try:
            return bool(h) and sys.platform == "win32" and bool(__import__("ctypes").windll.user32.IsHungAppWindow(h))
        except Exception:
            return False

    def _kill_hwnd(self, h):
        """그 창의 프로그램을 바로 강제 종료 (응답 없는 창은 눌러도 하얘지고 '프로그램 닫기' 창만 뜸)"""
        try:
            import ctypes
            import ctypes.wintypes as wt
            pid = wt.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            hp = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid.value)
            if hp:
                ctypes.windll.kernel32.TerminateProcess(hp, 0)
                ctypes.windll.kernel32.CloseHandle(hp)
                return True
        except Exception:
            pass
        return False

    def _kill_hung(self):
        """응답 없는 리니지M 창 전부 강제 종료 → 몇 개 껐는지"""
        n = 0
        for h in list(self._list_lineage_hwnds()):
            if self._is_hung(h) and self._kill_hwnd(h):
                n += 1
        if n:
            self._srv_log(f"🧹 '응답 없음' 리니지M 창 {n}개 → 강제 종료 ('프로그램 닫기'와 같음)")
            time.sleep(2)
        return n

    def _recover_test(self):
        """[복구 시험] — 서버가 끊긴 것처럼 복구 순서를 그대로 해 봄"""
        if not messagebox.askyesno("복구 시험", "서버가 끊긴 것처럼 복구를 시험합니다.\n\n"
                                   "· 리니지M 창을 전부 끄고\n· 접속기 '서버 온라인' 확인\n· 3분 기다린 뒤 통장 로그인\n"
                                   "· 시나리오2 다시 시작\n\n지금 할까요?", parent=self.root):
            return
        self._srv_log("🧪 [복구 시험] 버튼 → 서버 끊김처럼 복구 시작")
        if self.running:
            self._srv_flag = True                  # 하던 계정 멈추고 복구로
        else:
            threading.Thread(target=self._recover_server, daemon=True).start()

    # ================= 서버 리부트(접속 끊김) 자동 복구 =================
    def _tele_on(self):
        """통장 있는 지저성 마을로 지도 이동 (PC만, 지저성이동.txt 에 '끔'이면 안 함)"""
        if LAPTOP and not big_tele_ready():
            return False
        try:
            return open(os.path.join(BASE_DIR, "지저성이동.txt"), encoding="utf-8").read().strip() != "끔"
        except Exception:
            return True

    def _srv_log(self, m):
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + m + "\n")
        except Exception:
            pass

    def _launcher_off_now(self):
        """접속기 위치 (기준 위치에서 옮겨진 만큼) — 접속기 'ID' 글자로 찾음"""
        try:
            t = imread_gray(img_path("s2_idlabel.png")) if img_exists("s2_idlabel.png") else None
            if t is not None:
                x, y, _sc = find_on_screen(t, 0.8)
                if x is not None:
                    rx, ry = LAUNCHER_REF["s2_idlabel.png"]
                    self._launch_off = (int(x - rx), int(y - ry))
                    return self._launch_off
        except Exception:
            pass
        return getattr(self, "_launch_off", None)

    def _online_now(self):
        """지금 화면의 접속기에 '● 서버 온라인'이 보이는지 (누르지 않고 보기만)"""
        t = imread_gray(img_path("접속기_서버온라인.png")) if img_exists("접속기_서버온라인.png") else None
        if t is None:
            return None
        try:
            with mss.mss() as sc:
                shot = np.array(sc.grab(sc.monitors[0]))
            g = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
            r = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
            _, v, _, l = cv2.minMaxLoc(r)
            if v < 0.8:
                return False
            cx, cy = l[0] + t.shape[1] // 2, l[1] + t.shape[0] // 2
            dot = shot[max(0, cy - 3):cy + 4, max(0, cx - 51):cx - 43, :3].reshape(-1, 3).mean(0)   # BGR
            return bool(dot[1] - dot[2] > 50 or v >= 0.92)
        except Exception:
            return None

    def _server_online(self, refresh=True):
        """접속기 '● 서버 온라인' 확인 → True 온라인 / False 아님 / None 모름(접속기 못 찾음)
        ① 누르지 않고 먼저 봄 → ② ↻ 누르고 마우스를 비킨 뒤 15초 동안 1초마다 다시 봄"""
        if self._online_now():
            return True
        off = self._launcher_off_now()
        if not off:
            return None
        if refresh:
            self._click(SRV_REF_RELOAD[0] + off[0], SRV_REF_RELOAD[1] + off[1], 1)
            try:
                self.ms.position = (off[0] + 280, off[1] + 90)      # 접속기 로고 쪽으로 마우스 비키기
            except Exception:
                pass
            for _ in range(15):
                time.sleep(1.0)
                if self._online_now():
                    return True
        # 진단용: 접속기 화면 저장
        try:
            with mss.mss() as sc:
                shot = np.array(sc.grab(sc.monitors[0]))
            x0, y0 = max(0, off[0] + 300 - sc.monitors[0]["left"]), max(0, off[1] + 240 - sc.monitors[0]["top"])
            d = os.path.join(BASE_DIR, "막힘기록")
            os.makedirs(d, exist_ok=True)
            cv2.imencode(".png", shot[y0:y0 + 110, x0:x0 + 220])[1].tofile(
                os.path.join(d, time.strftime("%m%d_%H%M%S") + "_서버확인.png"))
        except Exception:
            pass
        return False

    def _disconnect_seen(self):
        """'서버와 접속이 끊어졌습니다' 문구 (images 폴더의 서버끊김*.png) 가 리니지M 창에 보이는지.
        창 크기마다 글자 크기가 달라서 0.6~1.5배로 바꿔 가며 찾음"""
        tpls = getattr(self, "_dc_tpls", None)
        if tpls is None:
            tpls = []
            for d in (IMG_DIR, IMG_DIR_LAP):
                try:
                    for f in sorted(os.listdir(d)):
                        if f.startswith("서버끊김") and f.endswith(".png"):
                            t = imread_gray(os.path.join(d, f))
                            if t is not None:
                                tpls += [cv2.resize(t, None, fx=k, fy=k) for k in np.arange(0.6, 1.51, 0.05)]
                except Exception:
                    pass
            self._dc_tpls = tpls
        if not tpls:
            return False
        try:
            with mss.mss() as sc:
                mon = sc.monitors[0]
                shot = cv2.cvtColor(np.array(sc.grab(mon)), cv2.COLOR_BGRA2GRAY)
            areas = []
            if sys.platform == "win32":
                import ctypes
                from ctypes import wintypes
                for h in self._list_lineage_hwnds():
                    rc = wintypes.RECT()
                    if ctypes.windll.user32.GetWindowRect(h, ctypes.byref(rc)) and rc.right - rc.left > 200:
                        areas.append((max(0, rc.left - mon["left"]), max(0, rc.top - mon["top"]),
                                      rc.right - mon["left"], rc.bottom - mon["top"]))
            if not areas:
                areas = [(0, 0, shot.shape[1], shot.shape[0])]
            for x0, y0, x1, y1 in areas:
                g = shot[y0:y1, x0:x1]
                for t in tpls:
                    if t.shape[0] >= g.shape[0] or t.shape[1] >= g.shape[1]:
                        continue
                    if cv2.minMaxLoc(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED))[1] >= 0.72:
                        return True
        except Exception:
            return False
        return False

    def _server_lost_check(self, why=""):
        """막혔을 때·로그인 실패 때: 접속 끊김 문구가 보이거나 접속기에서 서버가 온라인이 아니면 True"""
        if self._disconnect_seen():
            self._srv_log(f"🔌 '서버와 접속이 끊겼습니다' 문구 보임 {why}")
            return True
        # 잘못 판단하면 받는 캐릭터까지 꺼 버리니까: 20초 간격으로 3번 다 '온라인 아님'일 때만
        for k in range(3):
            st = self._server_online(True)
            if st is not False:
                return False
            if k < 2:
                self._srv_log(f"🔍 접속기 서버 온라인이 안 보임 {why} → 20초 뒤 다시 확인 ({k + 1}/3)")
                if not self._wait(20):
                    return False
        self._srv_log(f"🔌 접속기에서 서버가 온라인이 아님 (3번 확인) {why}")
        return True

    def _dismiss_error_popups(self):
        """게임이 비정상 종료될 때 뜨는 창 자동으로 닫기:
        'LineageM.exe - 0xE0000014' (ncguard 기록 창), 접속기 'OwnedGameExited' 같은 알림창"""
        if sys.platform != "win32":
            return 0
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        found = []
        hung_dlg = []

        def _txt(h):
            n = u.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            return b.value.strip()

        def _cls(h):
            b = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, b, 64)
            return b.value

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _l):
            try:
                if not u.IsWindowVisible(h):
                    return True
                t = _txt(h)
                if t.startswith("LineageM.exe") or (t == "리니지M 접속기" and _cls(h) == "#32770"):
                    found.append((h, t))
                elif t.startswith("리니지M") and "접속기" not in t and _cls(h) == "#32770":
                    hung_dlg.append(h)         # '프로그램이 응답하지 않습니다' 창
            except Exception:
                pass
            return True
        try:
            u.EnumWindows(cb, 0)
        except Exception:
            return 0
        if hung_dlg:
            # 응답 없는 게임 창 → 프로그램 닫기 (강제 종료하면 이 창도 같이 사라짐)
            if not self._kill_hung():
                for h in hung_dlg:
                    try:
                        u.PostMessageW(h, 0x0010, 0, 0)
                    except Exception:
                        pass
        for h, t in found:
            msg = ""
            try:
                parts = []

                @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                def ccb(c, _l):
                    if _cls(c) == "Static":
                        x = _txt(c)
                        if x:
                            parts.append(x)
                    return True
                u.EnumChildWindows(h, ccb, 0)
                msg = " ".join(parts)[:80]
            except Exception:
                pass
            try:
                u.PostMessageW(h, 0x0010, 0, 0)          # WM_CLOSE (= 확인/닫기)
            except Exception:
                pass
            seen = self.__dict__.setdefault("_popup_seen", set())
            if h in seen:
                continue
            seen.add(h)
            self._srv_log(f"🧯 오류 알림창 닫음: {t}" + (f" ({msg})" if msg else "")
                          + " — 게임이 비정상으로 꺼질 때 뜨는 창")
        return len(found)

    def _srv_watch(self):
        """돌리는 중 20초마다 '접속 끊김' 문구 확인 (문구 그림이 있을 때만)"""
        try:
            if self.running or getattr(self, "_recovering", False):
                self._dismiss_error_popups()
        except Exception:
            pass
        try:
            if self.running and not getattr(self, "_srv_flag", False) and not getattr(self, "_recovering", False):
                hung = [h for h in self._list_lineage_hwnds() if self._is_hung(h)]
                self._hung_n = (getattr(self, "_hung_n", 0) + 1) if hung else 0
                if self._hung_n >= 3:
                    self._hung_n = 0
                    self._srv_flag = True
                    self._srv_log(f"🔌 리니지M 창 {len(hung)}개가 1분 가까이 '응답 없음' (서버 강제 종료로 보임) → 복구 시작")
                elif self._disconnect_seen():
                    self._srv_flag = True
                    self._srv_log("🔌 '서버와 접속이 끊겼습니다' 문구 보임 → 하던 것 멈추고 복구 시작")
        except Exception:
            pass
        _t = threading.Timer(20, self._srv_watch)
        _t.daemon = True
        _t.start()

    def _close_all_lineage(self):
        """리니지M 창 전부 끄기 (서버 끊김 뒤)"""
        if sys.platform != "win32":
            return
        import ctypes
        import ctypes.wintypes as wt
        u = ctypes.windll.user32
        q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
        self._kill_hung()
        hs = list(self._list_lineage_hwnds())
        for h in hs:
            try:
                if not u.IsWindow(h):
                    continue
                u.ShowWindow(h, 9)
                u.SetForegroundWindow(h)
                time.sleep(0.4)
                self._tap(keyboard.Key.esc)
                time.sleep(0.4)
                u.PostMessageW(h, 0x0010, 0, 0)          # WM_CLOSE
                end = time.perf_counter() + 8
                while time.perf_counter() < end and u.IsWindow(h):
                    if q is not None:
                        qx, qy, _q = find_on_screen(q, 0.85)
                        if qx is not None:
                            self._click(qx + 88, qy + 80, 1)
                            time.sleep(1.0)
                    time.sleep(0.4)
            except Exception:
                pass
        time.sleep(2)
        for h in self._list_lineage_hwnds():          # 그래도 남은 창 → 프로그램 강제 종료
            try:
                pid = wt.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                hp = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid.value)
                if hp:
                    ctypes.windll.kernel32.TerminateProcess(hp, 0)
                    ctypes.windll.kernel32.CloseHandle(hp)
            except Exception:
                pass
        time.sleep(3)
        self._srv_log(f"🧹 리니지M 창 {len(hs)}개 끔 (남은 창 {len(self._list_lineage_hwnds())}개)")

    def _recv_account(self):
        """받는계정.txt (이 PC의 거래 받는 캐릭터 계정: '아이디 비번' 한 줄) — 깃에 안 올라가는 이 PC만의 파일"""
        try:
            with open(os.path.join(BASE_DIR, "받는계정.txt"), encoding="utf-8-sig") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = [x for x in re.split(r"[\s,/]+", line) if x]
                    if len(parts) >= 2:
                        return {"id": parts[0], "pw": parts[1], "name": ""}
        except Exception:
            pass
        return None

    def _recv_login(self, acc, cfg, pos):
        """받는 캐릭터 접속: 접속기 로그인 → 화면 터치(800x450) → 입장 → 애니메이션 넘기기 → 원래 자리로 창 옮기기"""
        with open(os.path.join(BASE_DIR, "시나리오2.json"), encoding="utf-8") as f:
            raw = json.load(f)["steps"]
        steps = []
        for st in raw:
            t = st.get("type")
            if t in ("smart", "hud_lv_check", "place_client") or st.get("image") == "s2_noclass.png":
                continue
            st = dict(st)
            st.pop("only_if", None)
            if t == "click_pos" and "애니메이션" not in st.get("memo", ""):
                st["launcher_rel"] = True
            if t == "click_pos" and "애니메이션" in st.get("memo", ""):
                st.update(until_hud=True, timeout=35, rel=st.get("rel") or [0.44, 0.6])
            steps.append(st)
        last = [x for x in steps if x.get("launcher_rel")]
        if last:
            last[-1]["snap_before"] = True
        steps = [x for x in steps if not (x.get("type") == "sleep" and "애니메이션" in x.get("memo", ""))]
        run = (lap_transform_steps(steps, geom=not SMALL_NORMAL)
               if (LAPTOP or SMALL_NORMAL) and lap_info() else steps)
        run = test_steps(small_steps(dist_anim_steps(dist_name_steps(dist_drop_steps(run)))))
        templates = {}
        for st in run:
            for _, fn, _ in step_images(st):
                if fn and fn not in templates and img_exists(fn):
                    templates[fn] = imread_gray(img_path(fn))
        self._client_hwnd = None
        self._new_client_hwnd = None
        self._pre_hwnds = None
        self._launcher_off_now()
        for st in run:
            if self.stop_flag.is_set():
                return False
            sd = dict(st)
            r = self._run_step(sd, templates, cfg, acc)
            if r == "retry" and sd.get("_err_hit") == "s2_이미실행.png":
                self._srv_log("받는 캐릭터 계정이 이미 실행 중 → 접속은 건너뜀")
                return True
            if r is not True:
                self._srv_log(f"받는 캐릭터 접속 실패 ({st.get('memo') or st.get('image')}): {r}"[:200])
                return False
            time.sleep(cfg.get("step_gap", 0.5))
        h = getattr(self, "_client_hwnd", None) or getattr(self, "_new_client_hwnd", None)
        if pos and h and sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.SetWindowPos(h, 0, int(pos[0]), int(pos[1]), 0, 0, 0x0001 | 0x0004)
                self._srv_log(f"받는 캐릭터 창 → 원래 자리 ({pos[0]},{pos[1]})")
            except Exception:
                pass
        # 이 창은 '이번 계정 창'이 아님 → 다음 계정이 끌 수 없게 기억 지움
        self._client_hwnd = None
        self._new_client_hwnd = None
        self._pre_hwnds = None
        try:
            os.remove(os.path.join(BASE_DIR, "새창.txt"))
        except Exception:
            pass
        return True

    def _ensure_receiver(self, cfg):
        """받는 캐릭터(통장) 창이 떠 있는지 확인 → 없으면 받는계정.txt 로 켜기 (서버 리부트 뒤 등)"""
        if sys.platform != "win32":
            return True
        rects = self._b_window_rects()
        if rects:
            rr = max(rects, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
            try:
                with open(os.path.join(BASE_DIR, "받는창위치.txt"), "w", encoding="utf-8") as f:
                    f.write(f"{rr[0]},{rr[1]}")
            except Exception:
                pass
            return True
        acc = self._recv_account()
        if not acc:
            if time.time() - getattr(self, "_recv_warn_t", 0) > 600:
                self._recv_warn_t = time.time()
                self._srv_log("⚠ 받는 캐릭터(통장) 창이 없는데 받는계정.txt 가 없어서 못 켬 → 매크로 창 [통장 계정] 버튼으로 적어 주세요")
            return False
        try:
            pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                             encoding="utf-8").read().strip().split(","))[:2]
        except Exception:
            pos = None
        self._srv_log(f"🏦 받는 캐릭터(통장) 창이 없음 → {acc['id']} 로그인")
        for k in range(8):
            if self.stop_flag.is_set():
                return False
            if self._recv_login(acc, cfg, pos):
                self._srv_log("✅ 받는 캐릭터(통장) 켬 → 시나리오 계속")
                return True
            self._close_new_client()
            self._dismiss_error_popups()
            self._srv_log(f"받는 캐릭터 켜기 {k + 1}번째 실패 → 1분 뒤 다시 (서버가 아직 안 켜졌을 수 있음)")
            if not self._wait(60):
                return False
        self._srv_log("⚠ 받는 캐릭터를 8번 켜 봤지만 실패 → 그래도 계속")
        return False

    # ================= 배포판: 처음 설정 =================
    def _snip(self, guide):
        """화면을 찍어 보여 주고, 마우스로 드래그한 부분을 잘라서 돌려줌 (취소하면 None)"""
        import base64
        wins = [w for w in (self.root, getattr(self, "_setup_win", None)) if w is not None]
        for w in wins:
            try:
                w.withdraw()
            except Exception:
                pass
        time.sleep(0.5)
        with mss.mss() as sc:
            mon = sc.monitors[0]
            shot = cv2.cvtColor(np.array(sc.grab(mon)), cv2.COLOR_BGRA2BGR)
        res = {"box": None}
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
        top.attributes("-topmost", True)
        cv = tk.Canvas(top, width=mon["width"], height=mon["height"], highlightthickness=0, cursor="cross")
        cv.pack()
        cur = {"shot": shot}

        def show(sh):
            ph = tk.PhotoImage(data=base64.b64encode(cv2.imencode(".png", sh)[1].tobytes()))
            cv.delete("all")
            cv.create_image(0, 0, image=ph, anchor="nw")
            cv.image = ph
            cv.create_rectangle(0, 0, mon["width"], 34, fill="#222", outline="")
            cv.create_text(12, 17, anchor="w", fill="#ffeaa7", font=("맑은 고딕", 13, "bold"),
                           text=guide + "   (마우스로 드래그 · 글자가 가려져 있으면 스페이스바 = 다시 찍기 · 취소 ESC)")
        show(shot)

        def retake(_e=None):
            # 공지 글자 등이 덮고 있을 때: 잠깐 숨겼다가 화면을 다시 찍음
            top.withdraw()
            top.update()
            time.sleep(0.35)
            with mss.mss() as sc2:
                cur["shot"] = cv2.cvtColor(np.array(sc2.grab(mon)), cv2.COLOR_BGRA2BGR)
            top.deiconify()
            top.attributes("-topmost", True)
            show(cur["shot"])
            top.focus_force()
        top.bind("<space>", retake)
        st = {}

        def down(e):
            st["x0"], st["y0"] = e.x, e.y
            st["r"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="#ff3b30", width=2)

        def move(e):
            if "r" in st:
                cv.coords(st["r"], st["x0"], st["y0"], e.x, e.y)

        def up(e):
            if "x0" not in st:
                return
            x0, x1 = sorted((st["x0"], e.x))
            y0, y1 = sorted((st["y0"], e.y))
            if x1 - x0 >= 8 and y1 - y0 >= 6:
                res["box"] = (x0, y0, x1, y1)
                top.destroy()
        cv.bind("<ButtonPress-1>", down)
        cv.bind("<B1-Motion>", move)
        cv.bind("<ButtonRelease-1>", up)
        top.bind("<Escape>", lambda e: top.destroy())
        top.focus_force()
        self.root.wait_window(top)
        for w in wins:
            try:
                w.deiconify()
            except Exception:
                pass
        if not res["box"]:
            return None
        x0, y0, x1, y1 = res["box"]
        return cur["shot"][y0:y1, x0:x1].copy()

    @staticmethod
    def _tight_text(img):
        """드래그한 부분에서 글자(밝은 부분)만 남기게 테두리를 2픽셀 여유로 자동으로 줄임"""
        try:
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            v = hsv[..., 2]
            thr = max(150, int(np.percentile(v, 93)))
            m = ((v >= thr) & (hsv[..., 1] <= 150)).astype(np.uint8)   # 글자는 흰색·하늘색 (풀숲 같은 진한 색 빼기)
            # 진한 파란 이름(혈맹원 등)도 글자로 봄
            mb = ((hsv[..., 0] >= 95) & (hsv[..., 0] <= 125) & (hsv[..., 1] >= 120) & (v >= 140)).astype(np.uint8)
            if int(mb.sum()) >= 12 and int(mb.sum()) > int(m.sum()):
                m = mb
            # 글자는 가운데쪽에 모여 있음 → 가운데 가로줄과 겹치는 덩어리만 남김 (가장자리 배경 밝은 점 빼기)
            n, lab, stats, _c = cv2.connectedComponentsWithStats(m, 8)
            keep = np.zeros_like(m)
            cy = img.shape[0] / 2
            for k in range(1, n):
                x, y, ww, hh, area = stats[k]
                if area >= 2 and y <= cy + img.shape[0] * 0.25 and y + hh >= cy - img.shape[0] * 0.25:
                    keep[lab == k] = 1
            ys, xs = np.where(keep > 0)
            if len(xs) < 6:
                return img
            x0, x1 = max(0, xs.min() - 2), min(img.shape[1], xs.max() + 3)
            y0, y1 = max(0, ys.min() - 2), min(img.shape[0], ys.max() + 3)
            if x1 - x0 < 8 or y1 - y0 < 6:
                return img
            return img[y0:y1, x0:x1].copy()
        except Exception:
            return img

    def _save_user_imgs(self, img, names):
        os.makedirs(USER_IMG_DIR, exist_ok=True)
        for n in names:
            if res_small() and n in RECV_NAME_IMGS:
                n = _N640_ALIAS.get(n, n)[:-4] + "_640.png"      # 640 창에서 찍은 것 → 따로 저장
            cv2.imencode(".png", img)[1].tofile(os.path.join(USER_IMG_DIR, n))
        _CTPL.clear()

    def _acc_manager(self):
        """계정 관리: 아이디·비번 칸에 넣고 [추가] / 목록에서 골라 [삭제] / 여러 개 붙여넣기"""
        par = getattr(self, "_setup_win", None) or self.root
        w = tk.Toplevel(par)
        w.title("계정 관리")
        w.attributes("-topmost", True)
        f = ttk.Frame(w, padding=10)
        f.pack(fill="both", expand=True)
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text="아이디").pack(side="left")
        e_id = ttk.Entry(top, width=18)
        e_id.pack(side="left", padx=(4, 10))
        ttk.Label(top, text="비밀번호").pack(side="left")
        e_pw = ttk.Entry(top, width=18)
        e_pw.pack(side="left", padx=4)
        info = ttk.Label(f, text="", foreground="#0b5394")
        cols = ("no", "id", "pw", "lv", "last")
        tv = ttk.Treeview(f, columns=cols, show="headings", height=16, selectmode="extended")
        for c, t, wd in zip(cols, ("#", "아이디", "비밀번호", "레벨", "마지막 접속·결과"), (40, 130, 110, 50, 260)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, anchor="w")

        def load():
            tv.delete(*tv.get_children())
            head, body = acc_table_load()
            _ok, _why, ent = perm_info() if DIST else (True, "", {"계정수": 9999})
            lim = int(ent.get("계정수", 50)) if _ok else 0
            for i, r in enumerate(body, 1):
                last = (r[6] or "") + ("  " + r[4] if r[4] else "")
                tag = ("over",) if DIST and i > lim else ()
                tv.insert("", "end", iid=r[1], values=(i, r[1], r[2], r[5], last), tags=tag)
            tv.tag_configure("over", foreground="#b2bec3")
            info.configure(text=f"계정 {len(body)}개" + (f" · 허가 {lim}개까지 (회색 줄은 안 돌림)" if DIST else ""))

        def add(_e=None):
            i, pw = e_id.get().strip(), e_pw.get().strip()
            if not i or not pw:
                messagebox.showinfo("계정 관리", "아이디와 비밀번호를 둘 다 넣어 주세요", parent=w)
                return
            head, body = acc_table_load()
            for r in body:
                if r[1] == i:
                    r[2] = pw
                    break
            else:
                body.append(["", i, pw] + [""] * (len(head) - 3))
            acc_table_save(head, body, force=True)
            e_id.delete(0, "end")
            e_pw.delete(0, "end")
            e_id.focus_set()
            load()
            self._refresh_setup()

        def delete():
            sel = set(tv.selection())
            if not sel:
                return
            if not messagebox.askyesno("계정 관리", f"고른 계정 {len(sel)}개를 지울까요?", parent=w):
                return
            head, body = acc_table_load()
            acc_table_save(head, [r for r in body if r[1] not in sel], force=True)
            load()
            self._refresh_setup()

        def from_file():
            from tkinter import filedialog
            fp = filedialog.askopenfilename(parent=w, title="계정 파일 (메모장 txt / 엑셀에서 저장한 csv)",
                                            filetypes=[("텍스트·CSV", "*.txt *.csv"), ("모든 파일", "*.*")])
            if not fp:
                return
            txt = ""
            for enc in ("utf-8-sig", "cp949"):
                try:
                    txt = open(fp, encoding=enc).read()
                    break
                except Exception:
                    continue
            self._add_accounts_text(txt, w)
            load()

        ttk.Button(top, text="추가 (Enter)", command=add).pack(side="left", padx=6)
        e_pw.bind("<Return>", add)
        e_id.bind("<Return>", lambda e: e_pw.focus_set())
        tv.pack(fill="both", expand=True, pady=6)
        info.pack(anchor="w")
        bot = ttk.Frame(f)
        bot.pack(fill="x", pady=(6, 0))
        form = os.path.join(BASE_DIR, "계정목록.csv")

        def open_form():
            if not os.path.exists(form):
                with open(form, "w", encoding="utf-8-sig", newline="") as ff:
                    ff.write("아이디,비밀번호\n")
            try:
                os.startfile(form)          # 엑셀(또는 메모장)로 열림
            except Exception as e:
                messagebox.showinfo("양식", f"이 파일을 열어 적어 주세요:\n{form}\n({e})", parent=w)

        def load_form():
            if not os.path.exists(form):
                messagebox.showinfo("양식", "먼저 [① 엑셀 양식 열기]로 양식을 만들고 적어 주세요.", parent=w)
                return
            txt = ""
            for enc in ("utf-8-sig", "cp949"):
                try:
                    txt = open(form, encoding=enc).read()
                    break
                except Exception:
                    continue
            self._add_accounts_text(txt, w)
            load()
        fb = ttk.LabelFrame(f, text=" 여러 개 한꺼번에 (엑셀 양식) ", padding=6)
        fb.pack(fill="x", pady=(8, 0))
        ttk.Label(fb, text="① 양식을 열어 A열=아이디, B열=비밀번호 로 적고 저장(Ctrl+S) → 엑셀 닫기 → ② 불러오기",
                  foreground="#0b5394").pack(anchor="w")
        fbb = ttk.Frame(fb)
        fbb.pack(anchor="w", pady=(4, 0))
        ttk.Button(fbb, text="① 엑셀 양식 열기", command=open_form).pack(side="left")
        ttk.Button(fbb, text="② 양식 불러오기", command=load_form).pack(side="left", padx=6)
        ttk.Button(bot, text="고른 계정 삭제", command=delete).pack(side="left")
        ttk.Button(bot, text="여러 개 붙여넣기", command=lambda: (self._paste_accounts(), w.after(500, load))).pack(side="left", padx=6)
        ttk.Button(bot, text="파일에서 불러오기", command=from_file).pack(side="left")
        ttk.Label(f, text="※ 위에서부터 순서대로 돌립니다. 비번이 틀린 계정은 다음 날부터 자동으로 건너뜁니다.",
                  foreground="#666").pack(anchor="w", pady=(6, 0))
        load()
        e_id.focus_set()

    def _add_accounts_text(self, txt, parent):
        """여러 줄 글 → 계정 추가 (한 줄에 아이디 비번)"""
        head, body = acc_table_load()
        idx = {r[1].strip(): r for r in body if len(r) > 1}
        add = upd = bad = 0
        for line in txt.splitlines():
            parts = [x for x in re.split(r"[\s,;]+", line.strip()) if x]
            if not parts or parts[0] in ("아이디", "ID", "id"):
                continue
            if len(parts) < 2:
                bad += 1
                continue
            i, pw = parts[0], parts[1]
            if i in idx:
                if idx[i][2] != pw:
                    idx[i][2] = pw
                    upd += 1
                continue
            row = ["", i, pw] + [""] * (len(head) - 3)
            body.append(row)
            idx[i] = row
            add += 1
        acc_table_save(head, body, force=True)
        messagebox.showinfo("계정 넣기", f"새로 넣음 {add}개 · 비번 바뀜 {upd}개" + (f" · 형식이 틀린 줄 {bad}개" if bad else "")
                            + f"\n지금 계정 {len(body)}개", parent=parent)
        self._refresh_setup()

    def _paste_accounts(self):
        """계정 붙여넣기 → accounts.csv 에 추가 (한 줄에 '아이디 비번')"""
        w = tk.Toplevel(getattr(self, "_setup_win", None) or self.root)
        w.title("계정 붙여넣기")
        w.attributes("-topmost", True)
        ttk.Label(w, text="한 줄에 계정 하나씩 '아이디 비밀번호'\n"
                          "예)  abc123 mypass1\n      def456 mypass2\n"
                          "엑셀에서 아이디·비번 두 칸을 같이 복사해 붙여넣어도 됩니다.", justify="left").pack(anchor="w", padx=10, pady=(10, 4))
        tx = tk.Text(w, width=50, height=18)
        tx.pack(padx=10)

        tx.insert("1.0", "")

        def save():
            self._add_accounts_text(tx.get("1.0", "end"), w)
            w.destroy()
        ttk.Button(w, text="저장", command=save).pack(pady=8)

    def _check_setup(self):
        """설정 확인: 지금 상태를 하나씩 검사해서 ✅/❌ 와 고치는 방법을 보여 줌"""
        par = getattr(self, "_setup_win", None) or self.root
        res = []

        def add(ok, name, tip=""):
            res.append(("✅" if ok else ("⚠" if ok is None else "❌"), name, "" if ok else tip))
        ok, why, ent = perm_info() if DIST else (True, "", {})
        add(ok, "사용 허가" + (f" ({ent.get('이름', '')}, 계정 {ent.get('계정수', 50)}개까지)" if ok else ""),
            why + " → ①의 PC번호를 관리자에게 보내고, 등록되면 1분 뒤 다시 확인")
        if sys.platform == "win32":
            try:
                dpi = ctypes.windll.user32.GetDpiForSystem()
                add(dpi == 96, f"윈도우 화면 배율 100% (지금 {round(dpi / 96 * 100)}%)",
                    "바탕화면 오른쪽 클릭 → 디스플레이 설정 → 배율 100% 로 바꾸고 로그아웃/재부팅")
            except Exception:
                pass
        if DIST:
            _sz = self._detect_ui_by_recv()
            if _sz:
                try:
                    with open(os.path.join(BASE_DIR, "화면크기.txt"), "w", encoding="utf-8") as f:
                        f.write(_sz)
                except Exception:
                    pass
                add(True, f"게임 글자 크기: {'큼 (큰 화면용 그림 사용)' if _sz == '큼' else '보통'}")
            else:
                add(None, f"게임 글자 크기 — 게임 화면이 안 보여서 못 잼 (저장된 값: {ui_size_saved() or '보통'})",
                    "통장 캐릭터가 게임 안에 있는 화면에서 다시 확인")
        t = imread_gray(img_path("s2_idlabel.png")) if img_exists("s2_idlabel.png") else None
        lx = find_on_screen(t, 0.8)[0] if t is not None else None
        add(lx is not None, "접속기가 화면에 보임", "외부 접속기(P25P32)를 켜 두세요 (다른 창에 가리지 않게)")
        add(bool(self._recv_account()), "통장 계정 입력됨", "② [입력]")
        nwin = len(self._list_lineage_hwnds())
        add(nwin >= 1, f"리니지M 창 {nwin}개 켜짐 (통장 창)", "통장 캐릭터로 게임에 들어가 두세요")
        for nm, label, tip in (("마_ewfw.png", "③ 통장 머리 위 이름", "통장이 보이는 화면에서 ③ [찍기]를 다시"),
                               ("마_ewfw목록.png", "④ 선택 대상 목록 이름", "통장을 선택한 뒤 ④ [찍기]"),
                               ("마_ewfw선택됨.png", "⑤ 위쪽 가운데 대상 이름", "통장을 선택한 뒤 ⑤ [찍기]")):
            _up = user_img(nm)
            if not _up:
                add(False, label + " 그림", tip)
                continue
            tt = imread_gray(_up)
            v = find_on_screen(tt, 0.75)[2] if tt is not None else 0
            if v < 0.75 and _is_deep_blue_name(nm):
                try:
                    tc = cv2.imdecode(np.fromfile(_up, np.uint8), cv2.IMREAD_COLOR)
                    with mss.mss() as sc:
                        shot = cv2.cvtColor(np.array(sc.grab(sc.monitors[0])), cv2.COLOR_BGRA2BGR)
                    vd = float(cv2.minMaxLoc(cv2.matchTemplate(_deep_blue_mask(shot), _deep_blue_mask(tc),
                                                               cv2.TM_CCOEFF_NORMED))[1])
                    if vd >= 0.6:
                        v = max(v, 0.75)
                except Exception:
                    pass
            if nm == "마_ewfw.png" and v < 0.75:
                # 머리 위 이름은 매크로가 '하늘색 글자만' 비교하는 방식도 씀 → 그 방식으로도 확인
                try:
                    tc = cv2.imdecode(np.fromfile(_up, np.uint8), cv2.IMREAD_COLOR)
                    with mss.mss() as sc:
                        shot = cv2.cvtColor(np.array(sc.grab(sc.monitors[0])), cv2.COLOR_BGRA2BGR)
                    bm, tm = _blue_text_mask(shot), _blue_text_mask(tc)
                    if tm.any():
                        vb = float(cv2.minMaxLoc(cv2.matchTemplate(bm, tm, cv2.TM_CCOEFF_NORMED))[1])
                        if vb >= 0.65:
                            v = max(v, 0.75)
                except Exception:
                    pass
            if v >= 0.75:
                add(True, f"{label} — 지금 화면에서 찾음 (일치도 {v:.2f})")
            else:
                add(None, f"{label} 그림 있음 — 지금 화면엔 안 보임 (일치도 {v:.2f})",
                    "그 이름이 보이는 화면에서 다시 확인하세요. 보이는데도 못 찾으면 글자만 딱 맞게 다시 찍기")
        try:
            body = acc_table_load()[1]
        except Exception:
            body = []
        add(len(body) > 0, f"계정 {len(body)}개 들어 있음", "⑥ [계정 관리]에서 추가")
        add(os.path.exists(os.path.join(BASE_DIR, "화면세팅함.txt")), "화면세팅 함", "⑦ [하기]")
        w = tk.Toplevel(par)
        w.title("설정 확인")
        w.attributes("-topmost", True)
        f = ttk.Frame(w, padding=10)
        f.pack()
        for mark, name, tip in res:
            r = ttk.Frame(f)
            r.pack(fill="x", anchor="w", pady=1)
            ttk.Label(r, text=mark, width=3).pack(side="left")
            ttk.Label(r, text=name).pack(side="left")
            if tip:
                ttk.Label(f, text="      → " + tip, foreground="#d63031", wraplength=560, justify="left").pack(anchor="w")
        bad = sum(1 for m, _, _ in res if m == "❌")
        ttk.Label(f, text=("모두 준비됨! [✅ 세팅 완료] 를 누르세요." if bad == 0 else f"❌ {bad}개를 고쳐 주세요.")
                  + "\n⚠ 는 지금 화면에 안 보여서 확인을 못 한 것 (통장·이름이 보이는 화면에서 다시 확인)",
                  foreground="#0b5394", justify="left").pack(anchor="w", pady=(8, 0))
        bf = ttk.Frame(f)
        bf.pack(pady=(8, 0))
        ttk.Button(bf, text="다시 확인", command=lambda: (w.destroy(), self._check_setup())).pack(side="left", padx=4)

        def done():
            try:
                with open(os.path.join(BASE_DIR, "세팅완료.txt"), "w", encoding="utf-8") as ff:
                    ff.write(time.strftime("%Y-%m-%d %H:%M:%S"))
            except Exception:
                pass
            w.destroy()
            sw = getattr(self, "_setup_win", None)
            if sw is not None:
                try:
                    sw.destroy()
                except Exception:
                    pass
                self._setup_win = None
            self.set_status("✅ 세팅 완료 — [실행 (F10)] 을 누르면 시작합니다", "#55efc4")
            messagebox.showinfo("세팅 완료", "세팅이 끝났습니다.\n매크로 창에서 [실행 (F10)] 을 누르세요.\n"
                                "(설정을 바꾸려면 언제든 [⚙ 처음 설정])", parent=self.root)
        if bad == 0:
            ttk.Button(bf, text="✅ 세팅 완료", command=done).pack(side="left", padx=4)
        else:
            ttk.Label(bf, text="(❌ 를 다 고치면 [세팅 완료] 버튼이 생겨요)", foreground="#888").pack(side="left", padx=4)

    def _refresh_setup(self):
        try:
            self._setup_refresh()
        except Exception:
            pass

    def _dist_setup(self):
        """배포판 처음 설정: PC번호 → 통장 계정 → 통장 이름 찍기 3가지 → 계정 → 화면세팅"""
        if getattr(self, "_setup_win", None) is not None:
            try:
                self._setup_win.lift()
                return
            except Exception:
                pass
        w = tk.Toplevel(self.root)
        self._setup_win = w
        w.title("처음 설정")
        w.attributes("-topmost", True)

        def _close():
            self._setup_win = None
            w.destroy()
        w.protocol("WM_DELETE_WINDOW", _close)
        f = ttk.Frame(w, padding=10)
        f.pack(fill="both")
        labs = {}

        def row(k, text, btn, cmd):
            r = ttk.Frame(f)
            r.pack(fill="x", pady=3)
            labs[k] = ttk.Label(r, text="  ", width=3)
            labs[k].pack(side="left")
            ttk.Label(r, text=text, width=46).pack(side="left")
            ttk.Button(r, text=btn, command=cmd).pack(side="left")

        me = pc_id()

        def copy_id():
            self.root.clipboard_clear()
            self.root.clipboard_append(me)
            messagebox.showinfo("PC번호", f"복사했습니다: {me}\n관리자에게 보내 주세요.", parent=w)

        def cap(names, guide, example, how):
            # 예시 그림(빨간 네모)을 먼저 보여 주고 → [찍기 시작]
            import base64
            g = tk.Toplevel(w)
            g.title("이렇게 찍으세요")
            g.attributes("-topmost", True)
            ttk.Label(g, text=how, justify="left", font=("맑은 고딕", 10, "bold")).pack(anchor="w", padx=10, pady=(10, 4))
            ep = os.path.join(BASE_DIR, "안내그림", example)
            try:
                im = cv2.imdecode(np.fromfile(ep, np.uint8), cv2.IMREAD_COLOR)
                ph = tk.PhotoImage(data=base64.b64encode(cv2.imencode(".png", im)[1].tobytes()))
                lb = tk.Label(g, image=ph)
                lb.image = ph
                lb.pack(padx=10)
            except Exception:
                ttk.Label(g, text="(예시 그림 없음 — 업데이트.bat 실행)").pack()
            ttk.Label(g, text="빨간 네모처럼 '이름 글자만' 딱 맞게 드래그하세요. 너무 크게 잡으면 배경까지 들어가 못 찾을 수 있어요.\n"
                              "[찍기 시작]을 누르면 화면이 멈춘 사진으로 바뀝니다 → 마우스로 드래그 → 저장 (취소는 ESC)",
                      foreground="#555", justify="left").pack(anchor="w", padx=10, pady=6)
            bf = ttk.Frame(g)
            bf.pack(pady=(0, 10))

            def go():
                g.destroy()
                img = self._snip(guide)
                if img is None:
                    return
                img = self._tight_text(img)
                # 크게 보여 주고 확인
                pv = tk.Toplevel(w)
                pv.title("이렇게 저장할까요?")
                pv.attributes("-topmost", True)
                big = cv2.resize(img, None, fx=5, fy=5, interpolation=cv2.INTER_NEAREST)
                ph2 = tk.PhotoImage(data=base64.b64encode(cv2.imencode(".png", big)[1].tobytes()))
                lb2 = tk.Label(pv, image=ph2, bg="black")
                lb2.image = ph2
                lb2.pack(padx=10, pady=10)
                ttk.Label(pv, text=f"크기 {img.shape[1]}x{img.shape[0]}  ·  이름 글자가 다 들어가고 잘린 데가 없으면 [저장]",
                          foreground="#555").pack()
                bb = ttk.Frame(pv)
                bb.pack(pady=8)

                def ok():
                    self._save_user_imgs(img, names)
                    pv.destroy()
                    self._refresh_setup()
                    messagebox.showinfo("저장", "저장했습니다.\n다 찍은 뒤 ⑧ [확인]으로 잘 찾는지 보세요.", parent=w)

                def again():
                    pv.destroy()
                    go()
                ttk.Button(bb, text="저장", command=ok).pack(side="left", padx=6)
                ttk.Button(bb, text="다시 찍기", command=again).pack(side="left", padx=6)
            ttk.Button(bf, text="찍기 시작", command=go).pack(side="left", padx=6)
            ttk.Button(bf, text="취소", command=g.destroy).pack(side="left", padx=6)

        row("pc", f"① PC번호 [{me}] → 관리자에게 보내기", "복사", copy_id)
        row("recv", "② 통장 계정 (서버 리부트 뒤 자동 로그인용)", "입력", lambda: (self._ask_recv_account(), self._refresh_setup()))
        row("head", "③ 통장 머리 위 이름 (아무 계정 화면에서 통장이 보일 때)", "찍기",
            lambda: cap(["마_ewfw.png", "마_ewfw2.png", "마_ewfw3.png"], "통장 캐릭터 머리 위 이름 글자만 딱 맞게 드래그",
                        "3_머리위이름.jpg",
                        "③ 계정 캐릭터로 접속한 게임 화면에서, 옆에 서 있는 통장 캐릭터 머리 위의\n    하늘색 이름 글자를 찍습니다."))
        row("list", "④ 왼쪽 '선택 대상' 목록 이름 (통장을 한 번 클릭한 뒤)", "찍기",
            lambda: cap(["마_ewfw목록.png", "s2_ewfw대상.png"], "왼쪽 '선택 대상' 목록의 통장 이름 글자만 드래그",
                        "4_선택대상목록.jpg",
                        "④ 같은 화면에서 통장 캐릭터를 한 번 클릭하면, 왼쪽 '선택 대상' 탭에\n    '1  통장이름' 이 생깁니다. 그 이름 글자를 찍습니다."))
        row("sel", "⑤ 위쪽 가운데 이름 (통장을 한 번 클릭한 뒤)", "찍기",
            lambda: cap(["마_ewfw선택됨.png", "s2_ewfw선택됨.png"],
                        "화면 위쪽 가운데 검은 띠의 통장 이름 글자만 드래그",
                        "5_위쪽가운데이름.jpg",
                        "⑤ 통장을 클릭했을 때 화면 위쪽 가운데 검은 띠(Ⓜ 표시 옆)에 나오는\n    통장 이름 글자를 찍습니다."))
        row("acc", "⑥ 계정 넣기·보기·지우기", "계정 관리", self._acc_manager)
        def _lay():
            try:
                open(os.path.join(BASE_DIR, "화면세팅함.txt"), "w").write(time.strftime("%Y-%m-%d %H:%M:%S"))
            except Exception:
                pass
            self.layout_setup()
            self.root.after(500, self._refresh_setup)
        row("lay", "⑦ 화면세팅 (통장 창 왼쪽 위·접속기 오른쪽 위로)", "하기", _lay)
        row("chk", "⑧ 설정 확인 (빠진 것·틀린 것 알려 줌)", "확인", self._check_setup)
        ttk.Label(f, text="※ 다 되면 매크로 창에서 [실행]. 처음에는 계정 몇 개만 넣고 돌려 보세요.\n"
                          "※ 찍은 그림은 '내그림' 폴더에 저장되고 업데이트해도 지워지지 않아요.",
                  foreground="#555", justify="left").pack(anchor="w", pady=(8, 0))
        stat = ttk.Label(f, text="", foreground="#0b5394", justify="left")
        stat.pack(anchor="w", pady=(6, 0))

        def refresh():
            ok, why, ent = perm_info()
            ue = lambda n: user_img(n) is not None
            try:
                nacc = len(acc_table_load()[1])
            except Exception:
                nacc = 0
            st = {"pc": ok, "recv": bool(self._recv_account()), "head": ue("마_ewfw.png"),
                  "list": ue("마_ewfw목록.png"), "sel": ue("마_ewfw선택됨.png"), "acc": nacc > 0,
                  "lay": os.path.exists(os.path.join(BASE_DIR, "화면세팅함.txt"))}
            st["chk"] = all(st.values())
            for k, v in st.items():
                labs[k].configure(text="✅" if v else "⬜")
            stat.configure(text=("허가됨: " + str(ent.get("이름", "")) + f" · 계정 {ent.get('계정수', 50)}개까지") if ok
                           else ("⛔ " + why))
        self._setup_refresh = refresh
        refresh()

    def _ask_recv_account(self):
        """받는계정.txt 적기 (통장 계정 아이디·비번)"""
        from tkinter import simpledialog
        cur = self._recv_account() or {}
        i = simpledialog.askstring("통장 계정", "이 PC의 거래 받는 캐릭터(통장) 계정 아이디:",
                                   initialvalue=cur.get("id", ""), parent=self.root)
        if not i:
            return
        pw = simpledialog.askstring("통장 계정", f"{i.strip()} 비밀번호:", show="*", parent=self.root)
        if not pw:
            return
        with open(os.path.join(BASE_DIR, "받는계정.txt"), "w", encoding="utf-8") as f:
            f.write("# 거래 받는 캐릭터(통장) 계정 — 이 PC에만 있음\n" + f"{i.strip()} {pw.strip()}\n")
        messagebox.showinfo("통장 계정", f"저장했습니다: {i.strip()}\n서버 리부트 등으로 통장 창이 꺼지면 자동으로 로그인합니다.",
                            parent=self.root)

    def _recover_server(self, resume=False):
        """서버 끊김 → 창 다 끄기 → 서버 온라인 될 때까지 기다리기 → 받는 캐릭터 켜기 → 시나리오2부터 다시"""
        self._recovering = True
        self.running = True
        ok_restart = False
        try:
            self.stop_flag.clear()
            self.ui(lambda: self.set_status("🔌 서버 끊김 → 복구 중 (F8 정지)", "#ffeaa7"))
            try:
                with open(os.path.join(BASE_DIR, "복구중.txt"), "w", encoding="utf-8") as f:
                    f.write(str(int(time.time())))
            except Exception:
                pass
            pos = None
            rects = [] if resume else self._b_window_rects()
            if rects:
                # 받는 캐릭터 창 자리 기억 (여러 개면 가장 큰 창)
                rr = max(rects, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
                pos = (rr[0], rr[1])
                try:
                    with open(os.path.join(BASE_DIR, "받는창위치.txt"), "w", encoding="utf-8") as f:
                        f.write(f"{pos[0]},{pos[1]}")
                except Exception:
                    pass
            else:
                try:
                    pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                                     encoding="utf-8").read().strip().split(","))[:2]
                except Exception:
                    pos = None
            if not resume:
                self._close_all_lineage()
            self._srv_log("⏳ 서버 온라인 될 때까지 30초마다 접속기 ↻ 눌러 확인")
            t0 = time.time()
            last_note = t0
            while not self.stop_flag.is_set():
                st = self._server_online(True)
                if st:
                    break
                if time.time() - last_note >= 300:
                    last_note = time.time()
                    self._srv_log(f"⏳ 아직 서버 온라인 아님 ({int((time.time() - t0) // 60)}분째)"
                                  + (" · 접속기를 못 찾음" if st is None else ""))
                left = int(time.time() - t0)
                self.ui(lambda l=left: self.set_status(f"🔌 서버 기다리는 중 ({l // 60}분 {l % 60}초, F8 정지)", "#ffeaa7"))
                if not self._wait(30):
                    break
            if self.stop_flag.is_set():
                return
            _w = max(60, 180 - int(time.time() - t0))     # 끊긴 뒤 최소 3분은 기다림 (서버가 막 켜진 직후 로그인 실패 방지)
            self._srv_log(f"✅ 서버 온라인 ({int((time.time() - t0) // 60)}분 기다림) → {_w}초 뒤 받는 캐릭터 켜기")
            if not self._wait(_w):
                return
            acc = self._recv_account()
            if self._list_lineage_hwnds():
                self._srv_log("받는 캐릭터 창이 이미 켜져 있음 (손으로 켬) → 접속은 건너뜀")
                acc = "skip"
            cfg = getattr(self, "_last_cfg", None) or {"game_keys": False, "step_gap": 0.5, "name_len": 8}
            if acc == "skip":
                pass
            elif not acc:
                self._srv_log("⚠ 받는계정.txt 가 없음 → 받는 캐릭터는 직접 켜 주세요 (2분 뒤 시나리오 시작)")
                if not self._wait(120):
                    return
            else:
                done = False
                for _try in range(8):
                    if self._recv_login(acc, cfg, pos):
                        done = True
                        break
                    self._close_new_client()
                    self._dismiss_error_popups()
                    self._srv_log(f"받는 캐릭터 켜기 {_try + 1}번째 실패 → 1분 뒤 다시")
                    if not self._wait(60):
                        return
                self._srv_log("✅ 받는 캐릭터 켬" if done else "⚠ 받는 캐릭터를 8번 켜 봤지만 실패 → 그래도 시나리오 시작")
                if not self._wait(5):
                    return
            ok_restart = True
        except Exception as e:
            self._srv_log(f"⚠ 서버 복구 중 오류: {e}"[:200])
            ok_restart = not self.stop_flag.is_set()
        finally:
            self._recovering = False
            self._srv_flag = False
            self.running = False
            if ok_restart and not self.stop_flag.is_set():
                try:
                    os.remove(os.path.join(BASE_DIR, "복구중.txt"))
                except Exception:
                    pass
                self._srv_log("▶ 서버 복구 끝 → 시나리오2부터 다시 시작")
                self.ui(lambda: self._run_chain("s2"))
            else:
                self.ui(lambda: self.set_status("정지됨", "#dfe6e9"))

    def _share_on(self):
        """계정나눔.txt 가 '같이'인지 (노트북이 PC 담당 계정도 함)"""
        try:
            with open(os.path.join(BASE_DIR, "계정나눔.txt"), encoding="utf-8-sig") as f:
                return any(l.strip().startswith("같이") for l in f if not l.strip().startswith("#"))
        except Exception:
            return False

    def _owner(self):
        if DIST:
            return "PC"
        return "노트북" if getattr(self, "_pc_mode", "데스크탑용") == "노트북용" else "PC"

    def _save_start_no(self):
        """시작 순번을 손으로 넣고 [저장](또는 Enter) → 다음 계정부터 그 번호로 시작 (다시 켜도 그대로)"""
        try:
            n = max(1, int(str(self.start_no_var.get()).strip()))
        except Exception:
            self.set_status("시작 순번은 숫자로 넣어 주세요", "#ff7675")
            return
        last_no_save(n - 1, "(직접지정)")          # 마지막 = n-1 → 다음은 n번부터
        self._start_no = n
        self._requeue = True                        # 돌리는 중이면 다음 계정부터 이 번호로
        self._refresh_last_no()
        self.set_status(f"💾 시작 순번 {n}번 저장 → 다음 계정부터 {n}번부터", "#55efc4")
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + f"💾 시작 순번 {n}번으로 저장 (손으로)\n")
        except Exception:
            pass

    def _refresh_last_no(self):
        try:
            n, i = last_no_load()
            self.last_no_var.set(f"마지막: {n}번 {i}" if n else "마지막: 없음")
        except Exception:
            pass

    def _load_acc_queue(self):
        """시나리오2: accounts.csv의 계정 목록 (오늘 이미 끝낸 계정은 빼고)"""
        done_today = set()
        day0 = game_day_start()
        if os.path.exists(S2_LOG_CSV) and not test_mode():
            try:
                with open(S2_LOG_CSV, encoding="utf-8-sig") as f:
                    for row in csv.reader(f):
                        if len(row) < 3:
                            continue
                        if "로그인 실패" in row[2]:
                            done_today.add(row[1])          # 아이디/비번 틀린 계정은 계속 건너뜀
                        elif not DIST and _parse_ts(row[0]) >= day0 and ("완료" in row[2] or "인식 실패" in row[2]):
                            done_today.add(row[1])          # 오늘 이미 한 계정 (배포판은 하루 제한 없음)
            except Exception:
                pass
        dropped = acc_drop_listed()                 # 뺄계정.txt에 적은 계정은 빼기
        out, seen = [], set(dropped)
        skipped_bad = 0
        other = 0
        me = self._owner()
        # 계정나눔.txt 에 '같이' → 노트북이 PC 담당 계정도 함 (PC는 앞번호부터, 노트북은 PC 계정을 뒷번호부터)
        share = False
        if me == "노트북":
            try:
                with open(os.path.join(BASE_DIR, "계정나눔.txt"), encoding="utf-8-sig") as f:
                    share = any(l.strip().startswith("같이") for l in f if not l.strip().startswith("#"))
            except Exception:
                share = False
        other_out = []
        if os.path.exists(ACCOUNTS_CSV):
            with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
                vi = ni = di = None
                _pos = 0                                   # 파일에서 몇 번째 계정인지 (순번 칸이 비어 있으면 이걸 순번으로)
                for row in csv.reader(f):
                    if row and len(row) > 1 and row[1] == "아이디":
                        vi = row.index("유효") if "유효" in row else None
                        ni = row.index("순번") if "순번" in row else None
                        di = row.index("담당") if "담당" in row else None
                        continue
                    if len(row) > 1 and row[1].strip():
                        _pos += 1
                    is_other = di is not None and len(row) > di and row[di].strip() and row[di].strip() != me
                    if is_other and not share and row[1] not in seen:
                        seen.add(row[1])
                        other += 1                 # 다른 PC 담당 계정
                        continue
                    if len(row) < 3 or row[1] in ("아이디", "") or row[1] in seen:
                        continue
                    seen.add(row[1])
                    lv = row[5] if len(row) > 5 else ""
                    res = row[4] if len(row) > 4 else ""
                    if getattr(self, "_s2_skip", {}).get(row[1]) == game_day_start():
                        continue                   # 오늘 '이미 실행 중'이었던 계정
                    if vi is not None and len(row) > vi and row[vi].strip().upper() == "N":
                        skipped_bad += 1           # 유효 N (로그인 실패·이미 실행 중) → 뺌
                        continue
                    if not lv and (_signup_not_done(res, self.steps) or "로그인 실패" in res):
                        skipped_bad += 1           # 가입이 안 된 계정 → 로그인 시도 안 함
                        continue
                    if row[1] not in done_today and not acc_done_today(row[1]):
                        _no = _int_or(row[ni], 0) if ni is not None and len(row) > ni else 0
                        if _no <= 0 and DIST:
                            _no = _pos                     # 배포판: 순번이 없으면 계정 목록 줄 번호 = 순번
                        (other_out if is_other else out).append(
                            {"id": row[1], "pw": row[2], "name": row[3] if len(row) > 3 else "",
                             "no": _no, "_ord": len(out) + len(other_out), "_other": bool(is_other)})
        # 순번대로 (순번 없는 건 맨 뒤) → '시작 순번'부터, 앞번호 중 안 한 건 맨 뒤로
        out.sort(key=lambda a: (a["no"] <= 0, a["no"], a["_ord"]))
        st = getattr(self, "_start_no", 0) or 0
        if st > 0:
            out = [a for a in out if a["no"] >= st or a["no"] <= 0] + [a for a in out if 0 < a["no"] < st]
            out.sort(key=lambda a: (0 if a["no"] >= st else (2 if a["no"] <= 0 else 1)))   # 안정 정렬: 순서 유지
        if DIST and out:
            # 허가 목록의 계정 수까지만 (accounts.csv 위에서부터)
            _ok, _why, _ent = perm_info()
            try:
                lim = int(_ent.get("계정수", 50))
            except Exception:
                lim = 50
            try:
                _h, _b = acc_table_load()
                _allowed = []
                for _r in _b:
                    if _r[1].strip() and _r[1].strip() not in _allowed:
                        _allowed.append(_r[1].strip())
                _allowed = set(_allowed[:lim])
                _n0 = len(out)
                out = [a for a in out if a["id"] in _allowed]
                if _n0 > len(out):
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + f"🔒 계정은 {lim}개까지만 허가됨 → {_n0 - len(out)}개 뺌\n")
            except Exception:
                pass
        if other_out:
            # PC 담당 계정: 내 계정 다 한 뒤, 뒷번호부터 (PC는 앞번호부터 하니까 서로 안 겹치게)
            other_out.sort(key=lambda a: (a["no"] <= 0, -a["no"]))
            out = out + other_out
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + f"시나리오2 할 계정 {len(out)}개 ({me} 담당"
                        + (f", 다른 PC 담당 {other}개 뺌" if other else "")
                        + (f", 그중 PC 담당 {len(other_out)}개 같이 함 (뒷번호부터)" if share else "")
                        + (f", {out[0]['no']}번부터" if out and out[0].get("no") else "") + ")\n")
        except Exception:
            pass
        if skipped_bad:
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + f"건너뛴 계정 {skipped_bad}개 (가입 전에 멈춤·유효 N)\n")
            except Exception:
                pass
        return out

    def _log_s2(self, acc, result):
        if test_mode():
            return                  # 테스트 모드: 시나리오2 기록 안 씀
        new = not os.path.exists(S2_LOG_CSV)
        try:
            with open(S2_LOG_CSV, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["시각", "아이디", "결과"])
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), acc["id"], result])
        except PermissionError:
            pass

    def _log_account(self, acc, result):
        try:
            with _ACC_LOCK:
                head, body = acc_table_load()
                col = _today_col()
                if col not in head:
                    head.append(col)
                    for r in body:
                        r.append("N")
                _now = time.strftime("%Y-%m-%d %H:%M:%S")
                row = [_now, acc["id"], acc["pw"], acc["name"], result,
                       str(acc.get("_level", "")), _now] + ["N"] * (len(head) - 7)
                for _c in ("순번", "담당", "유효"):
                    if _c in head:
                        row[head.index(_c)] = ""
                if "순번" in head:
                    _ni = head.index("순번")
                    row[_ni] = str(max([_int_or(r[_ni], 0) for r in body] + [0]) + 1)
                if "담당" in head:
                    row[head.index("담당")] = self._owner()
                if acc.get("_attended"):
                    row[head.index(col)] = "Y"
                old = next((r for r in body if r[1] == acc["id"]), None)
                if old is None:
                    body.append(row)
                else:
                    # 같은 아이디가 이미 있음 (F9로 이어서 등) → 새 줄 안 만들고 그 줄을 고침
                    old[2], old[3], old[4] = acc["pw"], acc["name"] or old[3], result
                    if acc.get("_level", ""):
                        old[5] = str(acc["_level"])
                    old[6] = _now
                    if acc.get("_attended"):
                        old[head.index(col)] = "Y"
                acc_table_save(head, body)
        except PermissionError:
            self.ui(lambda: messagebox.showwarning("기록 실패", "accounts.csv가 엑셀에서 열려 있어 기록하지 못했습니다.\n"
                                                           f"{acc['id']} / {acc['pw']} / {acc['name']}"))

    def _detect_ui_by_recv(self):
        """게임 글자 크기 재기: 통장 창 크기를 보고 (640 창이면 그림을 0.8배로 줄여서) 비교"""
        rr = None
        try:
            pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                             encoding="utf-8").read().strip().split(","))[:2]
            rr = next((o for o in self._other_lineage_rects()
                       if abs(o[0] - pos[0]) <= 25 and abs(o[1] - pos[1]) <= 25), None)
        except Exception:
            rr = None
        if rr is None:
            try:
                rs = [o for o in self._other_lineage_rects() if (o[2] - o[0]) > (o[3] - o[1])]
                rr = rs[0] if len(rs) == 1 else None
            except Exception:
                rr = None
        if rr is not None:
            small = (rr[2] - rr[0]) < 740           # 640x360 창 (가로 약 656)
            return detect_ui_size(small=small, rect=rr)
        return (detect_ui_size(small=True) or detect_ui_size()) if res_small() else detect_ui_size()

    def _reload_templates(self):
        """그림 배율이 바뀌면 (640 맞춤) 이미 읽어 둔 그림을 새 배율로 다시 읽음"""
        tp = getattr(self, "_tpl_ref", None)
        if isinstance(tp, dict):
            for k in list(tp.keys()):
                if img_exists(k):
                    tp[k] = imread_gray(img_path(k))

    def _worker(self, steps, templates, cfg, from_index=0, resume_acc=None):
        self._tpl_ref = templates
        loop = 0
        error = None
        acc_queue = None
        self._queue_day = None
        global EXTRA_SCALES
        # 노트북 전용 그림(images_노트북)이 있으면 그걸 쓰고, 없을 때만 1.25배로 다시 찾기
        EXTRA_SCALES = [1.25] if (getattr(self, "_pc_mode", "데스크탑용") == "노트북용" and not lap_info()) else []
        fail_streak = 0
        steps_have_smart = any(st.get("type") == "smart" for st in steps)
        self._last_cfg = cfg
        self._srv_flag = False
        self._srv_recover = False
        try:
            # 업데이트·재시작 전에 하던 계정 게임 창이 남아 있으면 기억해 둠 → 첫 계정 전에 끔 (창 3개 방지)
            if sys.platform == "win32" and not getattr(self, "_client_hwnd", None):
                import ctypes
                from ctypes import wintypes
                _h = int(open(os.path.join(BASE_DIR, "새창.txt")).read().strip())
                _u = ctypes.windll.user32
                if _h and _u.IsWindow(_h) and _h in self._list_lineage_hwnds():
                    _rc = wintypes.RECT()
                    _u.GetWindowRect(_h, ctypes.byref(_rc))
                    try:
                        _bp = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                                         encoding="utf-8").read().strip().split(","))[:2]
                    except Exception:
                        _bp = None
                    if not _bp or abs(_rc.left - _bp[0]) > 20 or abs(_rc.top - _bp[1]) > 20:
                        self._client_hwnd = _h
                        self._srv_log("🧹 재시작 전에 하던 계정 게임 창이 남아 있음 → 첫 계정 전에 끔")
        except Exception:
            pass
        try:
            if sys.platform == "win32":
                self._client_hwnd = getattr(self, "_client_hwnd", None)
        except Exception:
            pass
        try:
            while not self.stop_flag.is_set():
                loop += 1
                if cfg["repeat"] and loop > cfg["repeat"]:
                    break
                first = loop == 1 and from_index > 0
                if (cfg.get("acc_source") != "csv" and getattr(self, "_chain_mode", "") == "s1"
                        and getattr(self, "_chain_on", True) and game_day_start() != getattr(self, "_chain_day", None)):
                    # 시나리오2에서 넘어온 새 계정 만들기 중 → 05시 지남 → 다시 시나리오2 (기존 계정 다이아)
                    self._chain_next = "s2"
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + "🌅 05시 지남 → 시나리오2(기존 계정 다이아)로 돌아감\n")
                    except Exception:
                        pass
                    break
                if (cfg.get("acc_source") != "csv" and getattr(self, "_chain_mode", "") == "s1"
                        and getattr(self, "_chain_on", True) and self._owner() == "노트북"
                        and self._share_on() and not getattr(self, "_chain_share", False)):
                    # 새 계정 만들기 중에 계정나눔이 '같이'로 바뀜 → 시나리오2로 가서 PC 남은 계정도 함
                    self._chain_next = "s2"
                    self._chain_share = True
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + "🤝 계정나눔 '같이' → 시나리오2로 돌아가 PC 남은 계정도 함\n")
                    except Exception:
                        pass
                    break
                if getattr(self, "_upd_pending", False):
                    # 업데이트 기다리는 중 → 계정 하나 끝난 지금 멈춤 (게임 창이 안 남게)
                    self.stop_flag.set()
                    break
                if loop == 1:
                    acc_ensure_today()            # accounts.csv에 오늘 날짜 칸(N) 만들기
                if cfg.get("acc_source") == "csv":
                    if acc_queue is None:
                        acc_queue = self._load_acc_queue()
                        n_total = len(acc_queue)
                    _day = game_day_start()
                    if not DIST and getattr(self, "_queue_day", None) not in (None, _day):
                        # 오전 5시가 지나 새 날 → 오늘 날짜 칸(N) 만들고 계정 목록 다시 읽기
                        acc_ensure_today()
                        self._start_no = 1                 # 새 날 → 1번부터 다시
                        if acc_renumber_by_access():       # 오래 접속 안 한 순으로 순번 다시
                            self.ui(lambda: (self.start_no_var.set("1"), self._refresh_last_no()))
                        acc_queue = self._load_acc_queue()
                        n_total = len(acc_queue)
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + f"🌅 05시 지남 → 새 날 · 할 계정 {n_total}개 다시 불러옴\n")
                        except Exception:
                            pass
                    self._queue_day = _day
                    if not acc_queue:
                        acc_queue = self._load_acc_queue()      # 그 사이 새로 생긴 계정이 있으면 이어서
                    if not acc_queue and (test_mode() or DIST):
                        # 테스트 모드 / 배포판(하루 제한 없음): 다 돌았으면 05시 안 기다리고 처음부터 다시
                        _ln, _ = last_no_load()
                        self._start_no = (_ln + 1) if _ln else 0     # 한 바퀴 돈 뒤에도 마지막 한 계정 다음부터
                        acc_queue = self._load_acc_queue()
                        self._s2_skip = {}
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + "🔁 계정 다 돌음 → 처음부터 다시 (05시 기다림 없음)\n")
                        except Exception:
                            pass
                        if not acc_queue:
                            break
                    if not acc_queue and getattr(self, "_chain_on", True):
                        # 오늘 할 계정 다 끝냄 → 시나리오1(새 계정 만들기)로 넘어감 (05시 되면 다시 시나리오2)
                        self._chain_next = "s1"
                        self._chain_day = _day
                        self._chain_share = self._share_on()
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + "시나리오2 오늘 계정 다 끝냄 → 시나리오1(새 계정 만들기)로 넘어감\n")
                        except Exception:
                            pass
                        break
                    if not acc_queue:
                        # 오늘 할 계정 다 끝냄 → 다음 오전 5시까지 기다렸다가 다시 시작
                        nxt = _day + 86400 + 60
                        while not self.stop_flag.is_set() and time.time() < nxt:
                            left = int(nxt - time.time())
                            self.ui(lambda l=left: self.set_status(
                                f"시나리오2: 오늘 계정 다 끝냄 → 05시까지 대기 ({l // 3600}시간 {l % 3600 // 60}분 남음, F8 정지)",
                                "#55efc4"))
                            time.sleep(min(30, max(1, left)))
                        if self.stop_flag.is_set():
                            break
                        continue
                    if getattr(self, "_requeue", False):
                        self._requeue = False             # 시작 순번을 손으로 저장함 → 그 번호부터 다시 줄 세우기
                        _q2 = self._load_acc_queue()
                        if _q2:
                            acc_queue = _q2
                    acc = acc_queue.pop(0)
                    self._ensure_prev_closed()        # 지난 계정이 시간 초과 등으로 끝나 창이 남아 있으면 먼저 끔 (창 3개 방지)
                    self._client_hwnd = None
                    self._new_client_hwnd = None
                    self._ensure_receiver(cfg)        # 통장 창이 없으면(서버 리부트 등) 먼저 로그인
                    self._create = False
                    acc.setdefault("name", "")
                    try:
                        self._dismiss_error_popups()
                    except Exception:
                        pass
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"👤 {acc.get('no') or ''}번 {acc['id']} 시작"
                                    + (" (PC 담당 계정)" if acc.get("_other") else "")
                                    + f" · 남은 계정 {len(acc_queue)}개\n")
                    except Exception:
                        pass
                    if acc.get("no") and not acc.get("_other"):
                        # 이 계정 시작 = 마지막 순번 (끊고 다시 켜면 다음 번호부터)
                        last_no_save(acc["no"], acc["id"])
                        self.ui(lambda a=acc: (self.last_no_var.set(f"마지막: {a['no']}번 {a['id']}"),
                                               self.start_no_var.set(str(a["no"] + 1))))
                    self.ui(lambda a=acc, n=len(acc_queue): self.current_acc.set(
                        f"시나리오2 계정 → 아이디: {a['id']}  비번: {a['pw']}  (남은 계정 {n}개)"))
                elif first and resume_acc:
                    acc = resume_acc
                else:
                    self._ensure_prev_closed()        # 지난 계정 창이 남아 있으면 먼저 끔
                    self._client_hwnd = None          # 새 계정 → 새 게임 창을 다시 찾음
                    self._new_client_hwnd = None
                    self._ensure_receiver(cfg)        # 통장 창이 없으면 먼저 로그인
                    _nid = gen_id_kr()                  # 아이디 = ajrwn + 숫자3 + 영어1, 비번 = 아이디와 같게
                    acc = {"id": _nid, "pw": _nid, "name": gen_name()}
                    self._place_failed = False
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"🆕 시나리오1 새 계정 {_nid} (캐릭터 {acc['name']}) 시작\n")
                    except Exception:
                        pass
                self.last_acc = acc
                self._name_len_cfg = cfg.get("name_len", 8)
                used = bool(first and resume_acc)
                if cfg.get("acc_source") != "csv":
                    self.ui(lambda a=acc: self.current_acc.set(
                        f"현재 계정 → 아이디: {a['id']}  비번: {a['pw']}  캐릭터: {a['name']}"))
                lbl = f"{loop}/{cfg['repeat']}" if cfg["repeat"] else f"{loop}회째"
                result = "완료"
                retries = {}
                i = from_index if first else 0
                while i < len(steps):
                    s = steps[i]
                    if self.stop_flag.is_set():
                        result = f"{i + 1}단계에서 정지"
                        break
                    self.ui(lambda i=i, lbl=lbl: (
                        self.set_status(f"▶ {lbl} · {i + 1}단계  (F8 정지)", "#74b9ff"),
                        self.refresh_list(current=i, keep_sel=False)))
                    if s["type"] in ("type_id", "type_pw", "type_name"):
                        used = True
                    _oi = s.get("only_if")
                    if (_oi == "create" and not getattr(self, "_create", False)) or \
                            (_oi == "lv80" and not getattr(self, "_lv80", False)) or \
                            (_oi == "lv1" and getattr(self, "_lv80", False)):
                        i += 1           # 이 계정은 안 하는 단계(캐릭터 만들기 등) → 기다림 없이 바로 다음 (입장하기가 늦던 것)
                        continue
                    r = self._run_step(s, templates, cfg, acc)
                    if r is not True and r != "server_down" and getattr(self, "_srv_flag", False):
                        r = "server_down"
                    if r == "retry" and s.get("on_error") == "next_account" and s.get("_err_hit") != "s2_이미실행.png" \
                            and not s.get("_timeout") and self._server_lost_check("(로그인 실패)"):
                        r = "server_down"          # 서버 점검 중이라 로그인 안 됨 → 비번 틀림으로 적지 않음
                    elif r not in (True, "retry", "server_down") and i < 20 and self._server_lost_check(f"({i + 1}단계 실패)"):
                        r = "server_down"
                    if r == "server_down":
                        result = "서버 끊김 → 복구 뒤 다시"
                        self._srv_recover = True
                        if cfg.get("acc_source") == "csv" and acc_queue is not None:
                            acc_queue.insert(0, acc)
                        break
                    if r == "retry" and s.get("on_error") == "next_account":
                        if s.pop("_timeout", False):
                            result = f"인식 실패 ({i + 1}단계 화면 못 찾음) → 다음 계정"
                        else:
                            result = s.get("fail_text", "로그인 실패 (아이디/비번 틀림)") + " → 다음 계정"
                            hit = s.pop("_err_hit", None)
                            if hit == "s2_이미실행.png":
                                # 지금 다른 곳에서 접속 중인 계정 → 오늘(05시 전까지)은 다시 안 하고 다음 계정으로
                                result = "이 계정 게임이 이미 실행 중 → 다음 계정 (오늘은 건너뜀)"
                                self._s2_skip = getattr(self, "_s2_skip", {})
                                self._s2_skip[acc["id"]] = game_day_start()
                            elif cfg.get("acc_source") == "csv" and "로그인 실패" in result:
                                acc_set_valid(acc["id"], "N")      # 비번 틀림 → 시나리오2에서 빼기
                        break
                    if r == "retry":
                        retries[i] = retries.get(i, 0) + 1
                        if retries[i] > s.get("max_retries", 10):
                            r = f"캐릭터 생성을 {s.get('max_retries', 10)}번 다시 했지만 실패"
                        else:
                            # 새 이름으로 (한글 이름이 3번 안 되면 → 영어 이름으로 바꿈: 붙여넣기가 안 먹는 경우 대비)
                            acc["name"] = gen_name() if retries[i] <= 3 else gen_name_en(cfg["name_len"])
                            self.ui(lambda a=dict(acc), n=retries[i]: self.current_acc.set(
                                f"현재 계정 → 아이디: {a['id']}  비번: {a['pw']}  캐릭터: {a['name']}  (재시도 {n})"))
                            target = next((j for j, st in enumerate(steps) if st["type"] in IMAGE_STEPS
                                           and st.get("image") == s.get("goto_image")), None)
                            i = target if target is not None else i
                            if s.pop("_clicked_field", False) and target is not None:
                                i = target + 1      # 이름 칸은 이미 눌렀음 → 지우기부터
                            continue
                    if r is not True and r != "retry" and r != "stuck_next" and cfg.get("acc_source") != "csv" \
                            and steps_have_smart:
                        # 시나리오1: 단계가 실패하면 그 상태로 다음 단계를 누르면 엉뚱한 화면을 누름
                        # → 화면 저장 → 새 게임 창 끄기 → 새 계정으로 처음부터 (연속 5번 실패면 멈춤)
                        try:
                            with mss.mss() as _sc:
                                _raw = np.array(_sc.grab(_sc.monitors[0]))
                            self._save_stuck((None, 0, 0, {"raw": _raw}), f"{i + 1}단계실패",
                                             os.path.join(BASE_DIR, "실행기록.txt"))
                        except Exception:
                            pass
                        fail_streak += 1
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + f"⚠ 시나리오1 {i + 1}단계 실패 ({s.get('memo') or s.get('image', '')}): {r}"[:220]
                                        + f" → 게임 끄고 새 계정 (연속 {fail_streak}번째)\n")
                        except Exception:
                            pass
                        if fail_streak >= 5:
                            error = f"연속 {fail_streak}번 실패 ({i + 1}단계: {r}) → 멈춤. 막힘기록 폴더 확인"
                            result = f"{i + 1}단계 실패"
                            self.stop_flag.set()
                            break
                        self._close_new_client()
                        result = f"{i + 1}단계 실패 → 게임 끄고 새 계정으로 다시 ({r})"[:150]
                        break
                    if r is not True and cfg.get("keep_going") and not steps_have_smart:
                        # 실패해도 멈추지 않고 다음 단계로
                        self.ui(lambda i=i, r=r: self.set_status(f"⚠ {i + 1}단계 건너뜀: {r}"[:120], "#ffeaa7"))
                        r = True
                    if r is not True and r != "retry" and r != "stuck_next":
                        # 단계 실패 순간 화면도 막힘기록에 저장
                        try:
                            with mss.mss() as _sc:
                                _raw = np.array(_sc.grab(_sc.monitors[0]))
                            self._save_stuck((None, 0, 0, {"raw": _raw}), f"{i + 1}단계실패",
                                             os.path.join(BASE_DIR, "실행기록.txt"))
                        except Exception:
                            pass
                    if r == "stuck_next":
                        result = f"{i + 1}단계에서 2분 넘게 막힘 → 게임 끄고 다음 계정 (막힘기록 폴더 참고)"
                        if cfg.get("acc_source") != "csv":
                            fail_streak += 1
                            if fail_streak >= 5:
                                error = f"연속 {fail_streak}번 막힘 ({i + 1}단계) → 멈춤. 막힘기록 폴더 확인"
                                self.stop_flag.set()
                        if cfg.get("acc_source") == "csv" and acc_queue is not None and acc.get("_tries", 0) < 1:
                            acc["_tries"] = acc.get("_tries", 0) + 1
                            acc_queue.append(acc)           # 이 계정은 맨 뒤에서 한 번 더
                            result += " · 나중에 한 번 더"
                        break
                    if r is not True and cfg.get("acc_source") == "csv":
                        # 시나리오2: 한 계정이 막혀도 멈추지 않고 → 열린 새 게임 창 끄고 다음 계정으로
                        self._close_new_client()
                        result = f"{i + 1}단계 실패 → 게임 끄고 다음 계정"
                        if acc_queue is not None and acc.get("_tries", 0) < 1:
                            acc["_tries"] = acc.get("_tries", 0) + 1
                            acc_queue.append(acc)
                            result += " · 나중에 한 번 더"
                        self._log_line(f"⚠ {acc.get('id')} {i + 1}단계 실패: {r}") if hasattr(self, "_log_line") else None
                        break
                    if r is not True:
                        error = f"{loop}회째 {i + 1}단계 실패: {r}"
                        result = f"{i + 1}단계 실패"
                        self.stop_flag.set()
                        break
                    if not self._wait(cfg["step_gap"]):
                        result = f"{i + 1}단계 후 정지"
                        break
                    i += 1
                if DIST:
                    # 계정 하나 끝: 통장 창에 '게임을 종료하시겠습니까?'가 떠 있으면 → 취소 (ESC·X가 통장에 갔을 때)
                    try:
                        time.sleep(0.8)
                        self._fix_recv_exit_dialog()
                    except Exception:
                        pass
                if result == "완료":
                    fail_streak = 0
                if result == "완료" and cfg.get("acc_source") != "csv":
                    acc["_level"] = 80              # 시나리오1 한 바퀴 끝 = 프리패스로 80
                if cfg.get("acc_source") == "csv":
                    self._log_s2(acc, result)
                    if "로그인 실패" in result:
                        # 계정현황에서도 보이게 (다음부터는 자동으로 건너뜀)
                        acc_set_result(acc["id"], "로그인 실패 (가입 안 됐거나 비번 다름)")
                elif used and _signup_not_done(result, self.steps):
                    # 회원가입 버튼까지 못 감 → 서버에 없는 계정이라 accounts.csv에 안 적음
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"가입 전에 멈춤 → accounts.csv에 안 적음 ({acc['id']} · {result})\n")
                    except Exception:
                        pass
                elif used:
                    self._log_account(acc, f"[{from_index + 1}단계부터 이어서] {result}" if first else result)
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"🆕 시나리오1 {acc['id']} 결과: {result}"[:220] + "\n")
                    except Exception:
                        pass
                if self.stop_flag.is_set() or getattr(self, "_srv_recover", False):
                    break
                if not cfg["repeat"] or loop < cfg["repeat"]:
                    if not self._wait(cfg["loop_gap"]):
                        break
        except Exception as e:
            error = f"오류: {e}"
        finally:
            self.running = False
            if error:
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + f"⛔ 매크로 멈춤: {error}"[:250] + "\n")
                except Exception:
                    pass
            stopped = self.stop_flag.is_set()

            nxt_chain = getattr(self, "_chain_next", None)
            self._chain_next = None

            srv = getattr(self, "_srv_recover", False) and not stopped and not error
            self._srv_recover = False

            def done():
                self.refresh_list(keep_sel=False)
                if srv:
                    threading.Thread(target=self._recover_server, daemon=True).start()
                    return
                if nxt_chain and not stopped and not error:
                    self._run_chain(nxt_chain)
                    return
                if error:
                    self.set_status("실패해서 멈춤", "#ff7675")
                    messagebox.showwarning("멈춤", error)
                else:
                    self.set_status("정지됨" if stopped else "완료", "#dfe6e9" if stopped else "#55efc4")
            self.ui(done)

    # ================= 파일 =================
    def save(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialdir=BASE_DIR,
                                            initialfile=os.path.basename(getattr(self, "cur_path", "") or "시나리오.json"),
                                            filetypes=[("시나리오", "*.json")])
        if not path:
            return
        data = {"version": 2, "steps": self.steps, "account_source": getattr(self, "acc_source", "random"),
                "settings": {k: getattr(self, k).get() for k in
                             ("repeat", "step_gap", "loop_gap", "id_prefix", "id_len", "pw_len",
                              "name_len", "type_mode", "cap_delay", "keep_going")}}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        self.set_status("저장 완료", "#55efc4")

    def load(self, path=None):
        if self.running:
            return
        path = path or filedialog.askopenfilename(initialdir=BASE_DIR, filetypes=[("시나리오", "*.json")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.steps = [s for s in data["steps"] if s.get("type") in STEP_NAMES]
            self.cur_path = path
            self.acc_source = data.get("account_source", "random")
            for n, fn in SCENARIOS:
                if os.path.basename(path) == fn and hasattr(self, "scen_var"):
                    self.scen_var.set(n)
            last_launch = None
            for st in self.steps:
                # 접속기·가입창 좌표 클릭 → 접속기 위치 기준 (애니메이션 클릭은 게임 창 기준이라 제외)
                if st.get("type") == "click_pos" and "애니메이션" not in st.get("memo", ""):
                    st["launcher_rel"] = True
                    last_launch = st
                # 해상도: 1280x720 대신 800x450
                if st.get("image") == "14c_1280x720.png" and img_exists("14c_800x450.png"):
                    st["image"] = "14c_800x450.png"
            if last_launch is not None:
                last_launch["snap_before"] = True       # 마지막 접속기 클릭 = '접속하기' → 직전 창 목록 기억
            if self.acc_source == "csv" or os.path.basename(path).startswith("시나리오2"):
                # 시나리오2: 시나리오1의 출석/튜토리얼/마무리 단계가 섞여 들어갔으면 빼기
                self.acc_source = "csv"
                self.steps = [st for st in self.steps if not (st.get("type") == "smart" and
                              any(k in st.get("memo", "") for k in ("튜토리얼", "마무리", "출석 다이아", "ewfw거래")))]
                # 캐릭터 선택 화면에서 Lv80인지 확인 → Lv80: 시나리오2 규칙(출석·우편·거래) / Lv1: 시나리오1의 출석→튜토리얼→마무리→거래
                _ni = next((i for i, st in enumerate(self.steps) if st.get("image") == "s2_noclass.png"), None)
                if _ni is not None and not any(st.get("only_if") == "create" for st in self.steps):
                    self.steps[_ni]["on_error_create"] = True
                    self.steps[_ni]["memo"] = "'클래스를 선택해 주세요' = 캐릭터 없음 → 사신 만들기"
                    _name_chk = {"type": "check_error", "memo": "이름 생성 실패면 새 이름으로 다시",
                                 "image": "13c_에러메시지.png", "ok_image": "14e_입장하기_720.png",
                                 "dismiss_image": "13d_에러_닫기.png", "goto_image": "13_캐릭터이름칸.png",
                                 "timeout": 20, "threshold": 0.85, "max_retries": 10, "timeout_retry": True}
                    if img_exists("s1_이름에러.png"):
                        _name_chk.update(image="s1_이름에러.png", err_threshold=0.78,
                                         err_scales=[1.0, 1.01, 0.99, 1.02, 0.98], field_dx=5, field_dy=61)
                    _cs = [
                        {"type": "click", "memo": "(캐릭터 없음) 사신 선택", "image": "11_사신.png", "timeout": 60,
                         "threshold": 0.85, "clicks": 1, "offset_x": 0, "offset_y": 0},
                        {"type": "click", "memo": "(캐릭터 없음) 확인 버튼", "image": "12_확인버튼.png", "timeout": 20,
                         "threshold": 0.85, "clicks": 1, "offset_x": 0, "offset_y": 0},
                        {"type": "click", "memo": "(캐릭터 없음) 캐릭터 이름 칸", "image": "13_캐릭터이름칸.png", "timeout": 20,
                         "threshold": 0.85, "clicks": 1, "offset_x": -10, "offset_y": 0},
                        {"type": "clear", "memo": "남아있는 내용 전체 삭제", "count": 30},
                        {"type": "type_name", "memo": "랜덤 캐릭터명 (한글)"},
                        {"type": "click", "memo": "(캐릭터 없음) 캐릭터명 확인", "image": "13b_캐릭터명_확인.png", "timeout": 20,
                         "threshold": 0.85, "clicks": 1, "offset_x": 3, "offset_y": -2},
                        _name_chk,
                        {"type": "click", "memo": "(캐릭터 없음) 입장하기", "image": "14e_입장하기_720.png", "timeout": 30,
                         "threshold": 0.85, "clicks": 1, "offset_x": 5, "offset_y": 3},
                    ]
                    for _c in _cs:
                        _c["only_if"] = "create"
                        _c["group"] = "캐릭터 없음 → 사신 만들기"
                    self.steps[_ni + 1:_ni + 1] = _cs
                for _i, st in enumerate(self.steps):
                    # 입장 애니메이션은 Lv80도 뜸 → 레벨 상관없이, 게임 화면 보일 때까지 눌러서 넘김
                    if st.get("type") == "click_pos" and "애니메이션" in st.get("memo", "") and st.get("rel"):
                        st.pop("only_if", None)
                        st["until_hud"] = True
                        st["timeout"] = 35
                        st["memo"] = "입장 애니메이션 넘기기 (게임 화면이 4초 계속 보일 때까지, 없으면 1.5초마다 클릭)"
                        if _i + 1 < len(self.steps) and self.steps[_i + 1].get("type") == "sleep":
                            self.steps[_i + 1].pop("only_if", None)
                            self.steps[_i + 1]["seconds"] = 0.3
                    if st.get("image") == "s2_enter.png":
                        st["detect_lv80"] = True
                        # 게임 창이 800x450보다 조금 커도(1.1배 등) 입장하기를 찾음
                        st["scales"] = [1.0, 1.1, 1.05, 1.15, 1.2, 1.25, 0.95, 0.9, 0.85, 0.8, 0.75]
                    if st.get("type") == "smart":
                        st["only_if"] = "lv80"
                        st.setdefault("group", "Lv80: 출석 · 우편함 · ewfw 거래")
                upgraded = ""
                try:
                    with open(os.path.join(BASE_DIR, "튜토리얼규칙.json"), encoding="utf-8") as f:
                        _tut = json.load(f)
                    for w in _tut.get("steps", []):
                        _st = json.loads(json.dumps(w["step"], ensure_ascii=False))
                        _st["only_if"] = "lv1"
                        _st["group"] = "Lv1: " + _st.get("group", w["key"])
                        self.steps.append(_st)
                    upgraded = "Lv1 계정은 시나리오1 순서로 이어서 진행"
                except Exception:
                    pass
            else:
                upgraded = self._apply_tutorial_rules()
                for st in self.steps:
                    # 해상도 바꾸기: 바로 앞에서 누른 새 게임 창 안의 ≡ 메뉴만 (본캐·ewfw 창 X)
                    if st.get("image", "")[:4] in ("14a_", "14b_", "14c_", "14d_"):
                        st["skip_if_small"] = True
                        # ≡만 '새 게임 창 안'에서 찾음 (다른 창에도 ≡가 있어서)
                        # 게임 해상도·1280x720·저장은 ≡를 누른 뒤 열리는 메뉴/설정판이라 하나뿐 → 화면 전체에서
                        # (설정판은 게임 창 오른쪽 밖으로 튀어나와서 '창 안'으로 제한하면 못 누름)
                        is_menu = st.get("image", "").startswith("14a_")
                        st["same_window"] = is_menu
                        st["activate_first"] = is_menu
                        st["close_panel_after"] = st.get("image", "").startswith("14d_")
                        if st.get("image", "").startswith("14d_"):
                            st["pre_wait"] = 3.0          # 800x450 누르고 3초 뒤에 저장
                            # 800x450을 누르면 바로 창이 줄고 설정판이 닫히는 경우가 있음 → 저장이 없으면 그냥 다음으로
                            st["type"] = "click_if"
                            st["timeout"] = 4
                    # '화면을 터치해주세요': 큰 글자 또는 작은 글자(이미 1280x720) 둘 다 인정
                    if st.get("image") == "09_화면터치.png":
                        st["alt_images"] = ["s2_touch.png", "s2_touch2.png"]
                        st["activate"] = True
                        st["reclick_gap"] = 1.0
                        st["scales"] = [1.0, 1.1, 1.15, 1.2, 1.25, 1.3, 0.9]
                        st["threshold"] = min(float(st.get("threshold", 0.8)), 0.75)
                    # 입장 후 애니메이션 넘기기: 고정 화면 좌표 → 게임 창 안 위쪽 빈 곳 (창 위치가 바뀌어도 OK)
                    if st.get("type") == "click_pos" and "애니메이션" in st.get("memo", ""):
                        if "②" in st.get("memo", ""):
                            # 두 번째 클릭은 캐릭터를 움직이게 해서 뺌 (애니메이션은 한 번만 누르면 넘어감)
                            st.clear()
                            st.update({"type": "sleep", "seconds": 0.5, "memo": "애니메이션 클릭 ② 뺌 (한 번만 누름)"})
                        else:
                            # 캐릭터(화면 가운데) 기준 7시 방향 조금 아래 → 눌러도 거의 안 움직임
                            st["rel"] = [0.44, 0.6]
                    # 캐릭터 이름: 성공/에러 둘 다 안 보이면 → 창 닫고 새 이름으로 다시
                    if st.get("type") == "check_error" and st.get("goto_image") == "13_캐릭터이름칸.png":
                        st["timeout_retry"] = True
                        # '잘못된 캐릭터명입니다' 빨간 글자만 보고 판단 (칸 안 이름은 매번 달라서)
                        if img_exists("s1_이름에러.png"):
                            st["image"] = "s1_이름에러.png"
                            st.update(err_threshold=0.78, err_scales=[1.0, 1.01, 0.99, 1.02, 0.98],
                                      field_dx=5, field_dy=61)
            # '화면을 터치해 주세요': 글자가 늦게 뜸 → 해상도 바꾸고 창 옮긴 뒤에, 새 창 안에서 확인하고 터치
            ti = next((i for i, st in enumerate(self.steps) if st.get("image") == "09_화면터치.png"
                       and st.get("type") in IMAGE_STEPS), None)
            if ti is not None:
                old = self.steps.pop(ti)
                self.steps.insert(ti, {"type": "touch_new", "pre_wait": 0.5, "timeout": 180,
                                       "memo": old.get("memo") or "'화면을 터치해 주세요' (새 창 안에서 확인 후 터치)"})
            if not any(st.get("type") == "place_client" for st in self.steps):
                k = next((i for i, st in enumerate(self.steps) if st.get("image", "").startswith("14d_")), None)
                if k is not None:
                    self.steps.insert(k + 1, {"type": "place_client", "memo": "새 게임 창을 모니터 위쪽 가운데로 옮기기"})
            # 화면 터치 단계는 창 옮기기 바로 뒤로
            ti = next((i for i, st in enumerate(self.steps) if st.get("type") == "touch_new"), None)
            pi = next((i for i, st in enumerate(self.steps) if st.get("type") == "place_client"), None)
            if ti is not None and pi is not None and ti < pi:
                self.steps.insert(pi, self.steps.pop(ti))
            for st in self.steps:
                if st["type"] == "clear":
                    st["count"] = 14        # 아이디·비번 8자 → 14번이면 충분 (Ctrl+A·Del도 먼저 함)
                # 시나리오2 '화면 터치'·'캐릭터 없음' 확인: 새 게임 창 안에서만 (로딩 1분 넘게 걸려도 기다림)
                if st["type"] == "check_error" and st.get("image") in ("09_화면터치.png", "s2_noclass.png"):
                    st["in_new_window"] = True
                    st["timeout"] = max(float(st.get("timeout", 20)), 180)
                if st["type"] == "watch":
                    for r in st.get("rules", []):
                        norm_rule(r)
            for k, v in data.get("settings", {}).items():
                if hasattr(self, k):
                    getattr(self, k).set(v)
            self.refresh_list(keep_sel=False)
            self.set_status("불러오기 완료" + (f" · {upgraded}" if upgraded else ""), "#55efc4")
            if self.acc_source == "csv":
                self.root.title(f"매클 ver.{APP_VERSION} — {os.path.basename(path)} (accounts.csv 계정 사용)")
            elif upgraded:
                self.root.title(f"매클 ver.{APP_VERSION} — {upgraded}")
            else:
                self.root.title(f"매클 ver.{APP_VERSION} — ⚠ 튜토리얼규칙.json 없음 (예전 규칙)")
        except Exception as e:
            messagebox.showerror("불러오기 실패", str(e))

    def _apply_tutorial_rules(self):
        """폴더에 '튜토리얼규칙.json'이 있으면 튜토리얼/마무리(스마트 재생) 단계를 그 규칙으로 바꿈
        (예전 시나리오가 남아 있어도 항상 최신 규칙으로 돌도록)"""
        path = os.path.join(BASE_DIR, "튜토리얼규칙.json")
        if not os.path.isfile(path):
            return ""
        try:
            with open(path, encoding="utf-8") as f:
                tut = json.load(f)
        except Exception:
            return ""
        wanted = tut.get("steps") or [{"key": "튜토리얼", "step": tut["step"]}]
        last_idx = None
        def find(key):
            return next((i for i, st in enumerate(self.steps)
                         if st.get("type") == "smart" and key in st.get("memo", "")), None)
        for wi, w in enumerate(wanted):
            key, new_step = w["key"], json.loads(json.dumps(w["step"], ensure_ascii=False))
            idx = find(key)
            if idx is None:
                later = [find(x["key"]) for x in wanted[wi + 1:]]
                later = [i for i in later if i is not None]
                if later:
                    idx = min(later)            # 뒤에 올 단계 바로 앞에
                elif last_idx is not None:
                    idx = last_idx + 1
                else:
                    idx = len(self.steps)
                self.steps.insert(idx, new_step)
            else:
                self.steps[idx] = new_step
            last_idx = idx
        return f"튜토리얼 규칙 {tut.get('version', '')} 적용"

    def show_acc_status(self):
        """계정 현황 창: 아이디 · 레벨 · 오늘/어제 출석 · 마지막 접속 (5초마다 새로고침)"""
        w0 = getattr(self, "_acc_win", None)
        if w0 is not None:
            try:
                w0.destroy()
            except Exception:
                pass
            self._acc_win = None
            return
        win = tk.Toplevel(self.root)
        self._acc_win = win
        win.title("계정 현황")
        try:
            self.root.update_idletasks()
            rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
            rw, rh = max(self.root.winfo_width(), 575), self.root.winfo_height()
            H = 685
            y = max(0, ry + rh - H)
            win.geometry(f"{rw}x{H}+{rx}+{y}")
        except Exception:
            win.geometry("575x685")
        win.attributes("-topmost", True)
        top = ttk.Frame(win)
        top.pack(fill="x", padx=6, pady=4)
        summ = tk.StringVar(value="")
        ttk.Label(top, textvariable=summ, font=("맑은 고딕", 10, "bold")).pack(side="left")
        ttk.Button(top, text="닫기", command=self.show_acc_status).pack(side="right", padx=2)
        ttk.Button(top, text="엑셀로 열기", command=self.open_accounts).pack(side="right", padx=2)
        frm = ttk.Frame(win)
        frm.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        cols = ("no", "id", "lv", "today", "yday", "last")
        tv = ttk.Treeview(frm, columns=cols, show="headings")
        heads = {"no": "#", "id": "아이디", "lv": "Lv", "today": "오늘 출석", "yday": "어제", "last": "마지막 접속"}
        widths = {"no": 36, "id": 140, "lv": 40, "today": 80, "yday": 55, "last": 160}
        for c in cols:
            tv.heading(c, text=heads[c])
            tv.column(c, width=widths[c], anchor="center", stretch=(c in ("id", "last")))
        sb = ttk.Scrollbar(frm, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.tag_configure("y", foreground="#00a86b")
        tv.tag_configure("n", foreground="#636e72")
        tv.tag_configure("cur", background="#dfe6e9")

        def short(ts):
            v = _parse_ts(ts)
            if not v:
                return "-"
            d = (time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) -
                 time.mktime(time.strptime(time.strftime("%Y-%m-%d", time.localtime(v)), "%Y-%m-%d"))) // 86400
            hm = time.strftime("%H:%M", time.localtime(v))
            return f"오늘 {hm}" if d == 0 else (f"어제 {hm}" if d == 1 else time.strftime("%m/%d %H:%M", time.localtime(v)))

        def refresh():
            if getattr(self, "_acc_win", None) is not win:
                return
            try:
                head, body = acc_table_load()
                tc = _today_col()
                yc = time.strftime("%m/%d", time.localtime(game_day_start() - 86400))
                ti = head.index(tc) if tc in head else None
                yi = head.index(yc) if yc in head else None
                cur = (getattr(self, "last_acc", None) or {}).get("id")
                yview = tv.yview()
                tv.delete(*tv.get_children())
                ny = 0
                for k, r in enumerate(body, 1):
                    tod = r[ti] if ti is not None and ti < len(r) else "N"
                    yd = r[yi] if yi is not None and yi < len(r) else "-"
                    ny += tod == "Y"
                    last = r[6] if r[6] else r[0]
                    tags = ["y" if tod == "Y" else "n"] + (["cur"] if r[1] == cur else [])
                    tv.insert("", "end", values=(k, r[1], r[5] or "-", "✔ Y" if tod == "Y" else "N",
                                                 yd or "-", short(last)), tags=tags)
                tv.yview_moveto(yview[0])
                summ.set(f"전체 {len(body)}개 · 오늘 출석 {ny} · 남음 {len(body) - ny}   ({tc}, 05시 기준)")
            except Exception as e:
                summ.set(f"accounts.csv 읽기 실패: {e}")
            win.after(5000, refresh)

        def on_close():
            self._acc_win = None
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", on_close)
        refresh()

    def open_accounts(self):
        if os.path.exists(ACCOUNTS_CSV) and sys.platform == "win32":
            os.startfile(ACCOUNTS_CSV)
        else:
            messagebox.showinfo("알림", "아직 만들어진 계정이 없습니다.")

    def _on_close(self):
        import traceback
        _trace("창 닫기 호출됨: " + " / ".join(l.strip().splitlines()[0] for l in traceback.format_stack()[-4:-1]))
        self.stop_flag.set()
        self.root.destroy()


def _trace(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with open(os.path.join(BASE_DIR, "시작기록.txt"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def main():
    _trace(f"① 시작 · 파이썬 {sys.version.split()[0]} · 폴더 {BASE_DIR}")
    root = tk.Tk()
    _trace("② 창 만듦")
    app = ImageMacroApp(root)
    _trace("③ 화면 구성 완료")
    default = os.path.join(BASE_DIR, "시나리오2.json")
    _args = [a for a in sys.argv[1:] if a not in ("--setup", "--autostart")]
    path = _args[0] if _args else (default if os.path.exists(default) else None)
    if path:
        root.after(200, lambda: app.load(path))
    if "--setup" in sys.argv:
        root.after(1500, app.layout_setup)          # 화면세팅.bat → 켜자마자 화면 세팅
    if DIST and "--autostart" not in sys.argv:
        _need = not (perm_info()[0] and os.path.isfile(os.path.join(USER_IMG_DIR, "마_ewfw.png"))
                     and os.path.exists(os.path.join(BASE_DIR, "받는계정.txt")))
        if _need:
            root.after(1500, app._dist_setup)       # 배포판: 설정이 덜 됐으면 처음 설정 창
    elif not os.path.exists(os.path.join(BASE_DIR, "받는계정.txt")) and "--autostart" not in sys.argv:
        root.after(2500, app._ask_recv_account)     # 통장 계정이 아직 없음 → 한 번 물어봄
    _rec = os.path.join(BASE_DIR, "복구중.txt")
    _resume = False
    try:
        _resume = os.path.exists(_rec) and time.time() - int(open(_rec).read().strip() or 0) < 3 * 3600
    except Exception:
        _resume = False
    if "--autostart" in sys.argv and _resume:
        # 서버 복구 중에 업데이트로 다시 켬 → 복구 이어서 (창은 다시 안 끔)
        root.after(4000, lambda: threading.Thread(target=app._recover_server, kwargs={"resume": True},
                                                  daemon=True).start())
    elif "--autostart" in sys.argv:
        root.after(4000, app.start)                 # 업데이트 후 다시 켬 → 하던 것 이어서 실행
    root.after(8000, app._upd_check)                # 새 버전 확인 (1분마다)
    root.after(15000, app._srv_watch)               # 서버 끊김 문구 확인 (20초마다)
    root.deiconify()
    root.lift()
    _trace("④ 창 표시 · 대기 시작")
    root.mainloop()
    _trace("⑤ 창이 닫혀서 끝남")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        err = traceback.format_exc()
        try:
            with open(os.path.join(BASE_DIR, "오류기록.txt"), "w", encoding="utf-8") as f:
                f.write(err)
        except Exception:
            pass
        print(err)
        try:
            _r = tk.Tk()
            _r.withdraw()
            messagebox.showerror("프로그램 오류", err[-1500:])
        except Exception:
            pass
