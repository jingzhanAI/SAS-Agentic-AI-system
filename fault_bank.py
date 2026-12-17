"""Six contract families with four single and six paired faults apiece."""
from itertools import combinations
from random import Random

COLUMNS = "id school score days hours prior"
FAMILIES = {
    "classification": (
        "For every nonmissing score output id and flag. Score at least 70 plus days at least 90 are BOTH required.",
        """data actual(keep=id flag);
set roster;
if {missing} then delete;
flag=(score {score} 70 {logic} days {days} 90);
run;""",
        dict(missing=("missing(score)", "not missing(score)"), score=(">=", ">"),
             logic=("and", "or"), days=(">=", ">"))),
    "growth": (
        "For every row output id and gain. When both scores exist and hours is positive, gain equals (score minus prior) divided by hours. Otherwise gain is missing.",
        """data actual(keep=id gain);
set roster;
if hours {hours} 0 and n(score,prior)=2 then gain=(score {sign} prior) {op} hours;
else gain={fallback};
run;""",
        dict(hours=(">", "<"), sign=("-", "+"), op=("/", "*"), fallback=(".", "0"))),
    "summary": (
        "Summarize scores per school, one row per school. Output school, nonmissing count tested, arithmetic average avg, and highest top.",
        """proc summary data=roster {level};
class school;
var score;
output out=actual(drop=_type_ _freq_) {count}=tested {average}=avg {highest}=top;
run;""",
        dict(level=("nway", ""), count=("n", "nmiss"), average=("mean", "sum"), highest=("max", "min"))),
    "ranking": (
        "Within each school, keep just the highest score, choosing smallest id on a tie. Output school, id and score.",
        """proc sort data=roster out=ordered;
by school {direction} score {ties} id;
run;
data actual(keep=school id score);
set ordered;
by school;
if {edge}.school;
score=score+{adjust};
run;""",
        dict(direction=("descending", ""), ties=("", "descending"), edge=("first", "last"),
             adjust=("0", "1"))),
    "macro": (
        "For each row output id and aid. Award 100 if nonmissing score is strictly below the supplied cutoff AND days is at least 90. Otherwise award zero.",
        """%macro allocate(cutoff);
data actual(keep=id aid);
set roster;
aid={amount}*({present} and score {test} &cutoff and days {days} 90);
run;
%mend;
%allocate(70);""",
        dict(amount=("100", "10"), present=("not missing(score)", "missing(score)"),
             test=("<", "<="), days=(">=", ">"))),
    "join": (
        "One row per roster school including schools with no matches. Lookup has unique id but incomplete coverage. Output school, total roster size enrolled, matched count served and count passing (score >=70) passed.",
        """proc sql;
create table actual as select a.school, count({population}) as enrolled,
count({matched}) as served, sum(case when a.score {passmark} 70 then 1 else 0 end) as passed
from roster a {join} join lookup b on a.id=b.id group by a.school order by a.school;
quit;""",
        dict(population=("*", "a.score"), matched=("b.id", "a.id"),
             passmark=(">=", ">"), join=("left", "inner"))),
}


def cases(name):
    keys = list(FAMILIES[name][2])
    return {f"{name}-{i:02d}": set(combo) for i, combo in enumerate(
        [*combinations(keys, 1), *combinations(keys, 2)], 1)}


def source(name, faults, edits=None):
    _, template, options = FAMILIES[name]
    values = {k: pair[int(k in faults)] for k, pair in options.items()}
    if edits is not None:
        if not isinstance(edits, dict) or not edits or any(
                k not in values or v not in options[k] or values[k] == v for k, v in edits.items()):
            raise ValueError("Unknown or unchanged SAS slot")
        values.update(edits)
    return template.format(**values)


def fixture(seed):
    rng = Random(seed)
    rows = []
    for school in sorted(rng.sample(range(100, 999), 5)):
        for score, days, hours, prior in [(70, 90, 2, 62), (69, 90, 3, 60),
                (92, 80, 0, 75), (92, 94, 4, None), (None, 90, 2, 65),
                (55, 70, 1, 56), (70, 96, 2, 70), (84, 90, 2, 64)] + [
                (rng.randint(30, 89), rng.randint(60, 99), rng.randint(1, 5),
                 rng.randint(45, 96)) for _ in range(rng.randint(2, 8))]:
            rows.append((len(rows)+1, school, score, days, hours, prior))
    return rows


def table(name, columns, rows):
    data = "\n".join(" ".join("." if x is None else str(x) for x in r) for r in rows)
    return f"data {name};\ninput {columns};\ndatalines;\n{data}\n;\nrun;\n"


def inputs(name, seed):
    rows = fixture(seed)
    lookup = {i for i, s, *_ in rows if i % 3 and s != rows[-1][1]}
    header = table("roster", COLUMNS, rows) + table("lookup", "id", [(i,) for i in sorted(lookup)])
    groups = {s: [r for r in rows if r[1] == s] for s in sorted({r[1] for r in rows})}
    if name == "classification":
        cols = "id flag"
        expected = [(i, int(x >= 70 and d >= 90)) for i, _, x, d, *_ in rows if x is not None]
    elif name == "growth":
        cols = "id gain"
        expected = [(i, (x-p)/h if h and None not in (x, p) else None) for i, _, x, _, h, p in rows]
    elif name == "macro":
        cols = "id aid"
        expected = [(i, 100 if x is not None and x < 70 and d >= 90 else 0) for i, _, x, d, *_ in rows]
    else:
        expected = []
        for school, group in groups.items():
            scores = [r[2] for r in group if r[2] is not None]
            if name == "summary":
                cols = "school tested avg top"
                expected.append((school, len(scores), sum(scores)/len(scores), max(scores)))
            elif name == "ranking":
                cols = "school id score"
                expected.append((school, min(r[0] for r in group if r[2] == max(scores)), max(scores)))
            elif name == "join":
                cols = "school enrolled served passed"
                expected.append((school, len(group), sum(r[0] in lookup for r in group),
                                 sum(x >= 70 for x in scores)))
            else:
                raise ValueError(name)
    return header + table("expected", cols, expected)
