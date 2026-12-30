"""Release gate: new decline classifier must meet both quality targets.

A score selected after viewing the holdout cannot qualify as an independent test.
Abstentions remain missed outcomes; they may not be omitted from recall.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Evaluation:
    true_declines: int
    false_declines: int
    missed_declines: int
    macro_f1: float

    @property
    def precision(self):
        return self.true_declines / max(1, self.true_declines + self.false_declines)

    @property
    def recall(self):
        return self.true_declines / max(1, self.true_declines + self.missed_declines)

def assess(candidate: Evaluation, baseline: Evaluation, *, independent_holdout: bool,
           minimum_precision: float = .86, minimum_recall: float = .86) -> tuple[bool, tuple[str,...]]:
    reasons=[]
    if not independent_holdout:
        reasons.append("Нет нового независимого контрольного периода")
    if candidate.true_declines + candidate.missed_declines != baseline.true_declines + baseline.missed_declines:
        reasons.append("Несопоставимое число реальных спадов")
    if candidate.precision < minimum_precision:
        reasons.append("Недостаточная точность предупреждений")
    if candidate.recall < minimum_recall:
        reasons.append("Недостаточная полнота спадов")
    if candidate.macro_f1 < baseline.macro_f1:
        reasons.append("Ухудшена классификация трёх классов")
    return not reasons, tuple(reasons)
