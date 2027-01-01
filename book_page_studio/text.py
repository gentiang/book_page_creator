from dataclasses import dataclass


class TextValidationError(ValueError):
    pass


@dataclass(frozen=True)
class HyphenCandidate:
    id: str
    paragraph: int
    line: int
    left: str
    right: str


@dataclass(frozen=True)
class NormalizationResult:
    ready: bool
    text: str | None
    paragraphs: list[str]
    candidates: list[HyphenCandidate]


def extract_inclusive_range(source_text: str, start_phrase: str, end_phrase: str) -> str:
    source = source_text.replace("\r\n", "\n").replace("\r", "\n")
    start = start_phrase.strip()
    end = end_phrase.strip()
    if not source.strip():
        raise TextValidationError("Enter or transcribe the source text first.")
    if not start or not end:
        raise TextValidationError("Both inclusive start and end phrases are required.")

    start_count = source.count(start)
    if start_count != 1:
        raise TextValidationError(
            f"The start phrase must occur exactly once; found {start_count}. Use a longer, exact phrase."
        )
    end_count = source.count(end)
    if end_count != 1:
        raise TextValidationError(
            f"The end phrase must occur exactly once; found {end_count}. Use a longer, exact phrase."
        )

    start_index = source.index(start)
    end_index = source.index(end)
    if end_index < start_index or end_index + len(end) < start_index + len(start):
        raise TextValidationError("The end phrase must occur at or after the start phrase.")
    return source[start_index : end_index + len(end)]


def normalize_passage(
    passage: str, hyphen_decisions: dict[str, str] | None = None
) -> NormalizationResult:
    decisions = hyphen_decisions or {}
    source = passage.replace("\r\n", "\n").replace("\r", "\n")
    if any(ord(character) < 32 and character not in "\n\t" for character in source):
        raise TextValidationError("The passage contains unsupported control characters.")

    grouped_lines: list[list[str]] = []
    current_group: list[str] = []
    for line in source.split("\n"):
        if line.strip():
            current_group.append(" ".join(line.split()))
        elif current_group:
            grouped_lines.append(current_group)
            current_group = []
    if current_group:
        grouped_lines.append(current_group)
    if not grouped_lines:
        raise TextValidationError("The inclusive passage is empty.")

    candidates: list[HyphenCandidate] = []
    paragraphs: list[str] = []
    complete = True
    for paragraph_index, lines in enumerate(grouped_lines, start=1):
        combined = lines[0]
        for line_index in range(len(lines) - 1):
            left = lines[line_index]
            right = lines[line_index + 1]
            if left.endswith("-") and len(left) > 1 and right:
                candidate = HyphenCandidate(
                    id=f"p{paragraph_index}-l{line_index + 1}",
                    paragraph=paragraph_index,
                    line=line_index + 1,
                    left=left,
                    right=right,
                )
                candidates.append(candidate)
                decision = decisions.get(candidate.id)
                if decision == "remove":
                    combined = combined[:-1] + right if combined.endswith("-") else combined + right
                elif decision == "keep":
                    combined += right
                else:
                    complete = False
                    combined += "\n" + right
            else:
                combined += " " + right
        paragraphs.append(combined)

    candidate_ids = {candidate.id for candidate in candidates}
    unknown_ids = set(decisions) - candidate_ids
    if unknown_ids:
        raise TextValidationError("Hyphen review is stale. Review the passage again.")
    invalid = [key for key, value in decisions.items() if value not in {"remove", "keep"}]
    if invalid:
        raise TextValidationError("Each line-end hyphen must have a remove or keep decision.")

    if not complete:
        return NormalizationResult(False, None, [], candidates)
    return NormalizationResult(True, "\n\n".join(paragraphs), paragraphs, candidates)
