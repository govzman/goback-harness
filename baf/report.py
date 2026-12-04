"""Build the A-11 comparison matrix from raw GoBack benchmark results."""

import argparse
import json
import statistics
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from full_cases import ALL_CASES


TASK_IDS = [case.id for case in ALL_CASES]
CODE_TASK_IDS = [case.id for case in ALL_CASES if case.code_check]
GROUPS = {
    **{f"Б{index}": [task for task in TASK_IDS if task.startswith(f"B{index}.") or task == f"G{index}"]
       for index in range(1, 9)},
    "G9 · JSON Pointer": [task for task in TASK_IDS if task.startswith("G9.")],
    **{task: [task] for task in ("C1", "C2", "C3", "GC1")},
}
COMPOSITE_STEPS = {
    "C1": ("Б2", "Б1", "Б7", "Б4", "Б5"),
    "C2": ("Б2", "Б8", "Б7", "Б3"),
    "C3": ("Б1", "Б6", "Б5", "Б4"),
    "GC1": ("Б2", "Б1", "G7", "Б4", "Б3"),
}
TRANSPORT_ERRORS = (
    "Cannot reach the GoBack server",
    "Model credentials unavailable",
    "Model response was interrupted",
    "Model returned HTTP",
    "Model stopped with error",
    "Model stopped with subscription_sharing_usage",
)


def load_trials(paths, repeats):
    pairs = defaultdict(dict)
    for path in paths:
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                key = row["task"], row["repeat"]
                if key[0] not in TASK_IDS or not 1 <= key[1] <= repeats:
                    raise ValueError(f"{path}:{line_number}: unexpected trial {key}")
                trials = pairs[row["pair"]]
                if key in trials:
                    raise ValueError(f"{path}:{line_number}: duplicate trial {key} for {row['pair']}")
                trials[key] = row
    if not pairs:
        raise ValueError("No benchmark trials found")
    for pair, trials in pairs.items():
        models = {model for row in trials.values() for model in row["models"]}
        if "fixture" in models or len(models) > 1:
            raise ValueError(f"{pair}: expected one live model, found {', '.join(sorted(models))}")
        if any(row["pass"] and not row["models"] for row in trials.values()):
            raise ValueError(f"{pair}: successful trial with no live model recorded")
    return pairs


def use_code_recheck(pairs, rechecks, repeats):
    expected = {(task, repeat) for task in CODE_TASK_IDS for repeat in range(1, repeats + 1)}
    for pair, recheck in rechecks.items():
        if pair not in pairs or recheck.keys() != expected or not expected <= pairs[pair].keys():
            raise ValueError(f"{pair}: expected every code-check trial in the original run and the recheck")
        models = {model for trials in (pairs[pair], recheck) for row in trials.values() for model in row["models"]}
        if len(models) != 1:
            raise ValueError(f"{pair}: the original run and recheck must use the same live model")
        pairs[pair].update(recheck)
    return tuple(rechecks)


def matrix_cell(trials, tasks, repeats):
    by_repeat = [[trials[task, repeat] for task in tasks if (task, repeat) in trials]
                 for repeat in range(1, repeats + 1)]
    rows = [row for batch in by_repeat for row in batch]
    if not rows:
        return "—"
    expected = len(tasks) * repeats
    passed = sum(row["pass"] for row in rows)
    complete_scores = [sum(row["pass"] for row in batch) for batch in by_repeat if len(batch) == len(tasks)]
    spread = f"{min(complete_scores)}–{max(complete_scores)} / {len(tasks)}" if len(complete_scores) >= 2 else "—"
    duration = statistics.median(row["duration_ms"] for row in rows) / 1000
    inputs = sum(row["input_tokens"] for row in rows)
    outputs = sum(row["output_tokens"] for row in rows)
    return (f"{passed}/{len(rows)} ({len(rows)}/{expected} запусков)<br>"
            f"{spread} за повтор · {duration:.1f} с · {inputs}/{outputs} ток.")


def basis_check(trials, repeats):
    eligible, failures = 0, []
    for composite, steps in COMPOSITE_STEPS.items():
        prerequisites = [task for step in steps for task in GROUPS.get(step, [step])]
        for repeat in range(1, repeats + 1):
            row = trials.get((composite, repeat))
            if row is None or row.get("reason", "").startswith(TRANSPORT_ERRORS):
                continue
            if all(trials.get((task, repeat), {}).get("pass") for task in prerequisites):
                eligible += 1
                if not row["pass"]:
                    failures.append(f"{composite} (#{repeat})")
    return eligible, failures


def paired_results(left, right):
    results = Counter()
    for key in left.keys() & right.keys():
        a, b = left[key], right[key]
        if a["reason"].startswith(TRANSPORT_ERRORS) or b["reason"].startswith(TRANSPORT_ERRORS):
            continue
        results[a["pass"], b["pass"]] += 1
    return results


def report(pairs, repeats, rechecked=()):
    expected = len(TASK_IDS) * repeats
    complete = sum(len(trials) == expected
                   and any(row["models"] for row in trials.values()) for trials in pairs.values())
    print("# Матрица БАФ")
    print(f"\nПолные пары с живой моделью — {complete}/{len(pairs)}. "
          f"На пару запланировано {expected} запусков при числе повторов {repeats}.")
    if rechecked:
        print(f"\nУ пар {', '.join(rechecked)} результаты всех {len(CODE_TASK_IDS)} задач со скрытыми "
              "проверками взяты из отдельного прогона с исправленным чекером.")
    print("\nВ каждой ячейке указаны успехи среди выполненных запусков, покрытие, диапазон успехов "
          "между полными повторами, медиана времени запуска и сумма учтённых входных/выходных токенов. "
          "Сбои входят в число выполненных запусков.")
    print("\n| БАФ | " + " | ".join(pair.replace("|", "\\|") for pair in pairs) + " |")
    print("|" + " --- |" * (len(pairs) + 1))
    for group, tasks in [*GROUPS.items(), ("Все задачи", TASK_IDS)]:
        print(f"| {group} | " + " | ".join(matrix_cell(trials, tasks, repeats) for trials in pairs.values()) + " |")
    for pair, trials in pairs.items():
        missing = [f"{task} (#{repeat})" for repeat in range(1, repeats + 1)
                   for task in TASK_IDS if (task, repeat) not in trials]
        transport = Counter(row["reason"] for row in trials.values()
                            if row["reason"].startswith(TRANSPORT_ERRORS))
        if missing:
            print(f"\n**{pair}** — пропущено {len(missing)} запусков. " + ", ".join(missing) + ".")
        if transport:
            reasons = ", ".join(f"{reason} × {count}" for reason, count in transport.most_common())
            print(f"\n**{pair}** — сбои связи и ошибки API. {reasons}.")
    if len(pairs) > 1:
        print("\n## Сравнение на совпадающих попытках")
        print("\nСравниваем одинаковые задачи и номера повторов, которые завершились у обеих пар "
              "без зарегистрированного сбоя связи или ошибки API.")
        for (left_name, left), (right_name, right) in combinations(pairs.items(), 2):
            counts = paired_results(left, right)
            print(f"- **{left_name}** и **{right_name}** — совпали {sum(counts.values())} попыток. "
                  f"Успех только у первой пары — {counts[True, False]}, только у второй — {counts[False, True]}.")
    print("\n## Проверка свойства базиса")
    print("\nУчитываются составные задачи, для которых в том же повторе прошли все относящиеся к их "
          "разложению атомарные проверки и записан исход самой составной задачи. "
          "Сбои связи и ошибки API учитываются в общей матрице.")
    for pair, trials in pairs.items():
        eligible, failures = basis_check(trials, repeats)
        if eligible:
            print(f"- **{pair}** — прошли {eligible - len(failures)}/{eligible} таких составных задач."
                  + (f" Контрпримеры — {', '.join(failures)}." if failures else ""))
        else:
            print(f"- **{pair}** — ни у одной составной задачи такое условие не выполнено.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, nargs="+")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--code-recheck", action="append", type=Path, help="corrected results for all code-check tasks")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least one")
    try:
        pairs = load_trials(args.results, args.repeats)
        rechecked = use_code_recheck(pairs, load_trials(args.code_recheck, args.repeats), args.repeats) if args.code_recheck else ()
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    report(pairs, args.repeats, rechecked)


if __name__ == "__main__":
    main()
