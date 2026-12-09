import re, pathlib
p = pathlib.Path("frontend/src/features/dashboard/DashboardPage.tsx")
s = p.read_text(encoding="utf-8")
pat = re.compile(r'<div className="meal-tabs">.*?출발지에서 시작</span>(\r?\n)(\s*)</div>', re.S)
m = pat.search(s); assert m, "meal-tabs 블록 못 찾음"
nl, ind = m.group(1), m.group(2)
new = ('<div className="meal-tabs">{/* [P7-3a-3] 다른 섹션과 같은 작은 탭 · 오른쪽 */}' + nl +
       ind + '  <MealSeg value={meal} onChange={setMeal} counts={mealCount} label="식사 구분" />' + nl +
       ind + '  <span className="muted small">지도·남은 경로·관제에 적용 · 중식·석식 노선은 각각 출발지에서 시작</span>' + nl +
       ind + '</div>')
s = s[:m.start()] + new + s[m.end():]
p.write_text(s, encoding="utf-8")

c = pathlib.Path("frontend/src/styles.css")
css = c.read_text(encoding="utf-8")
old = ".meal-tabs > .seg { margin-left: 0; }"
assert css.count(old) == 1, "P7-3a-2 줄 없음"
css = css.replace(old, "/* [P7-3a-3] 지도 식사 탭: 다른 섹션처럼 오른쪽 · 작은 탭(MealSeg) */\n"
  ".meal-tabs { display: flex; align-items: center; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }\n"
  ".meal-tabs > .seg { margin-left: 0; }")
c.write_text(css, encoding="utf-8")
print("OK")
