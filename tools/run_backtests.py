"""Run the backtest for the 5 preset bundles and write data/signals/backtest_results.json and docs/backtest.md.
No network. Usage: python tools/run_backtests.py"""
import json, os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from idle_cash.signals import load_catalog
from idle_cash.backtest import backtest_plan, preset_plan, LIMITS
from idle_cash.messages import render_backtest

TODAY = "2026-12-13"


def pct(x):
    return "-" if x is None else f"{x:.1f}%"


def main():
    cat = load_catalog()
    out, md = {}, ["# 경고·진입 신호 백테스트 (3단계)", "",
                   f"실행일 {TODAY}. 추천 묶음 5개를 과거 자료로 돌린 결과. `python tools/run_backtests.py`로 다시 만들 수 있음.", "",
                   "방법", "",
                   "- 매달 말(기술적 묶음은 매주 금요일) 그때까지 발표된 값만으로 경고·진입을 판단. 다음 달(주) 평균 가격에 산다고 봄",
                   "- 경고: 정한 개수 이상 켜지면. 진입: 정한 개수 이상 켜지고, 설정에 따라 경고 중엔 미룸",
                   "- 되돌림 조건(예: VIX 30 넘었다가 25 아래)은 켜진 뒤 약 60일 유지, 다시 위험 구간에 들어가면 꺼짐",
                   "- '경고 땐 현금, 진입 땐 다시 들어감' 규칙을 그냥 들고 있기와 비교",
                   "- 학습 기간에서 개수·미룸 조합을 골라(점수 = 연 수익률 ÷ 최대 낙폭, 진입 알림 3번 이상) 검증 기간에 확인", "",
                   "| 묶음 | 기간(학습 끝) | 내 설정 검증: 연·낙폭 | 들고 있기 검증 | 학습에서 고른 조합 | 그 조합 학습 (들고 있기) | 그 조합 검증 | 진입 알림 뒤 12개월 평균 (전체 평균) |",
                   "|---|---|---|---|---|---|---|---|"]
    for key in cat["presets"]:
        r = backtest_plan(preset_plan(cat, key), cat, TODAY)
        out[key] = r
        m, b = r["mine"], r["best"]
        h = str(r["horizons"][-1])
        md.append(f"| {r['plan_name']} | {r['period']['from']}~{r['period']['to']} ({r['period']['split']}) "
                  f"| {pct(m['valid']['strategy']['cagr'])}, {pct(m['valid']['strategy']['mdd'])} "
                  f"| {pct(m['valid']['buy_hold']['cagr'])}, {pct(m['valid']['buy_hold']['mdd'])} "
                  f"| 경고 {b['warn_k']}·진입 {b['entry_k']}{'·미룸' if b['block_entry_on_warn'] else ''} "
                  f"| {pct(b['train']['strategy']['cagr'])}, {pct(b['train']['strategy']['mdd'])} ({pct(b['train']['buy_hold']['cagr'])}, {pct(b['train']['buy_hold']['mdd'])}) "
                  f"| {pct(b['valid']['strategy']['cagr'])}, {pct(b['valid']['strategy']['mdd'])} "
                  f"| {pct(m['all']['entry_after'][h])} ({pct(m['all']['all_after'][h])}), {m['all']['n_entry']}번 |")
    md += ["", "한계", ""] + [f"- {x}" for x in LIMITS]
    md += ["", "Goyal & Welch (2008), RFS 21(4): 매크로 변수의 주식 수익 예측은 표본 밖에서 대부분 실패. "
           "이 결과도 검증 기간에서 '들고 있기'보다 수익이 낮은 경우가 많음. 그래서 에이전트는 사고팔지 않고 알림만 줌.", ""]
    for key, r in out.items():
        md += [f"## {r['plan_name']}", "", "```", render_backtest(r), "```", ""]
        md += ["지표 하나씩 (전체 기간)", ""]
        for a in r["alone"]:
            parts = []
            if "entry_n" in a:
                parts.append(f"진입 {a['entry_n']}번, 뒤 12개월 평균 {pct(a['entry_12'])}, 오른 비율 {a['entry_hit']}%")
            if "warn_n" in a:
                parts.append(f"경고 {a['warn_n']}번, 뒤 12개월 평균 {pct(a['warn_12'])}")
            md.append(f"- {a['name']}: " + "; ".join(parts))
        md.append("")
    json.dump(out, open(os.path.join(HERE, "data/signals/backtest_results.json"), "w"), indent=1, ensure_ascii=False)
    open(os.path.join(HERE, "docs/backtest.md"), "w").write("\n".join(md))
    print("\n".join(md[:20]))


if __name__ == "__main__":
    main()
