# Smart Import

Upload files, screenshots, or pasted text; the system recognizes questions in the background, and you review them before saving: **New Import → background recognition → review → save**. All imports live on the **Import** page in the sidebar, and refreshing or closing the page never loses progress.

## Parsing Methods

- **AI Recognition**: works with any layout; images always use AI Recognition.
- **Tag-Based Parsing**: parses by tags such as `【题目】【选项】【答案】` without AI — instant and free.
- **Auto** (default): uses Tag-Based Parsing when the document contains tags such as `【题目】`, otherwise AI Recognition.

## Supported Formats

| Type | Extensions | AI Recognition | Tag-Based Parsing |
|------|--------|:---:|:---:|
| Word | `.docx` | ✅ | ✅ |
| PDF | `.pdf` | ✅ | ✅ (digital PDFs with selectable text only) |
| Markdown / plain text | `.md` `.txt`, pasted text | ✅ | ✅ |
| Markdown archive | `.zip`, or select a folder | ✅ | ✅ |
| Image | `.png` `.jpg` `.webp`, etc., pasted screenshots | ✅ (vision model) | — |

- **Archive / folder**: upload Markdown together with its local images as a single import; selected folders are zipped automatically.
- **PDF**: the text layer is used by default; scans or garbled text layers fall back to page-by-page vision recognition automatically. You can also turn on **Recognize PDF as Images**, which suits two-column or formula-heavy papers. Vision recognition handles up to 30 pages per import and doesn't crop question images automatically. Prefer Word / Markdown source files when available.

::: tip Prerequisites
AI Recognition requires an active model in [AI Providers & Models](/en/admin/ai-config): text uses the text model; images and vision-recognized PDFs use the **vision model**. Tag-Based Parsing needs no AI configuration.
:::

## Import Flow

### 1. New Import

Click **New Import**, drag files onto the page, or press `Ctrl/⌘ + V` to paste a screenshot or text. You can select multiple files; each becomes its own import.

- **Target Question Bank**: defaults to the current one; recognized questions and images belong to it.
- **Parsing Method**: Auto / AI Recognition / Tag-Based Parsing.
- **Answer**: Use Answers from Document (default), or Let AI Fill In Answers and Explanations. Applies to AI Recognition only.
- **Recognize PDF as Images**: shown only for PDFs when not using Tag-Based Parsing.
- **Save Automatically After Recognition**: skips review; for well-formatted documents from reliable sources.

The parsing method and automatic-save setting are remembered; other options reset each time.

### 2. Background Recognition

Imports are queued in the background, showing the current stage (reading document → recognizing questions → matching knowledge points) and how many imports are ahead. You can leave the page while it runs, or **Cancel Import** at any time. The desktop app sends a system notification when an import finishes, fails, or pauses.

### 3. Review

View and edit each question's stem, type, options, answer, explanation, approach, difficulty, and AI-suggested tags; delete questions you don't need, or **Discard Import**.

If a PDF extracted from its text layer has garbled formulas or out-of-order columns, click **Retry with Vision** (this discards the current review results).

### Duplicate Check

Each question is compared with the question bank and with the other questions in this import (same rules as [Duplicate Check](/en/features/questions#duplicate-check)). Duplicate standalone questions are unselected by default; highly similar ones are only flagged. Keeping a question selected confirms importing it.

### 4. Save

After you confirm, the questions are saved in bulk and linked to this import for filtering by batch. You can also **save as a composition**, choosing its owner (you or a team), title, and folder.

## Tag-Based Parsing

### Tags

Each question starts at `【题目】` and ends at the next `【题目】` or the end of the file. Tags accept full-width `【】` or half-width `[]` brackets and may be preceded by a question number.

| Tag | Aliases | Notes |
|------|------|------|
| `【题目】` | 题干 | **Required**; also separates questions |
| `【题型】` | 类型 | 单选 / 多选 / 判断 / 填空 / 解答 / 选项匹配 (single / multiple choice, true-false, fill-in-the-blank, free response, option matching); inferred if omitted |
| `【选项】` | — | `A. … B. …` inside the block, or `【选项A】【选项B】` one by one |
| `【答案】` | 参考答案 | Letters for choice questions (e.g. `AB`); `对/错` for true-false |
| `【解析】` | 详解, 解答 | Explanation; multi-line |
| `【思路】` | 分析 | Approach; multi-line |
| `【小结】` | 总结 | Summary; multi-line |
| `【难度】` | — | 1–5, or 简单 / 中等 / 困难 (easy / medium / hard) |

English aliases such as `[question]`, `[type]`, `[options]`, `[answer]`, `[analysis]`, `[thinking]`, `[summary]`, and `[difficulty]` also work.

```
【题目】下列关于集合的说法正确的是
【选项】A. 空集是任何集合的子集  B. 0 是空集  C. {0} 是空集  D. 以上都不对
【答案】A
【解析】空集是任何集合的子集。

【题目】判断：0 是自然数
【答案】对

【题目】1 + 1 = ____
【答案】2
```

**Type inference**: options + one letter → single choice; options + several letters → multiple choice; no options + `对/错/√/×` → true-false; stem contains `____` → fill-in-the-blank; otherwise → free response.

### Material Groups

| Tag | Notes |
|------|------|
| `【题目材料】name` | Declares a material; the name is optional but needed for reuse |
| `【题组】name` | Starts a group; without a name it refers to the latest material |
| `【题组结束】` | Optional; following questions become standalone again |

```
【题目材料】材料一
阅读下面的文字，完成后续题目。

【题组】材料一
1.【题目】请概括题目材料的主要内容
【答案】略

2.【题目】下列理解正确的是
【选项】A. 选项一  B. 选项二
【答案】A
【题组结束】

【题目】题组后的独立题
【答案】略
```

- Structural tags must be on their own line.
- A group also ends when a new group starts, a new material is declared, a question-type heading appears, or the file ends.
- A material can be reused by several groups — just write `【题组】材料一` again.
- Duplicate material names, unknown material references, or empty materials/groups block saving during review.

### Unified Answer Section

When answers are collected at the end, add `【答案区】` after the questions (aliases: `【答案表】` `【统一答案】` `【答案速查】`; heading text may precede it):

```
参考答案【答案区】
| 题号 | 1 | 2 |
|:---:|:---:|:---:|
| 答案 | B | C |

1．B因为……
2．C因为……
12．【答案】20/21【解析】此人患色盲的概率……
```

- **Answers** come from the `题号 | 答案` (number | answer) table; **explanations** come from numbered paragraphs, with any repeated leading answer removed.
- Explicit `【答案】` / `【解析】` tags in a numbered paragraph take precedence — useful for fill-in-the-blank and free-response questions.

### Fault Tolerance

The parser never stops because of formatting problems in individual questions. Missing or out-of-range answers, empty stems, and similar issues are flagged with yellow warnings on the review page so you can fix them on the spot.

## Import Status

| Status | Meaning |
|------|------|
| Queued | Waiting for background recognition |
| Recognizing | Reading the document, recognizing questions, or matching knowledge points |
| Awaiting Review | Recognized; waiting for review and saving |
| Paused | The AI service is temporarily unavailable; see below |
| Completed | Questions saved |
| Failed | The document couldn't be read, no questions were found, or the AI couldn't process it; can **Recognize Again** |
| Cancelled | Cancelled or discarded; can **Recognize Again** |

### When the AI Fails

- **Temporary problems** (rate limits, timeouts, network drops): retried automatically, then paused if they keep failing.
- **Service or configuration problems** (quota exhausted, invalid API key, no model): pauses this import and queued AI imports using the **same provider**. Tag-based imports and imports using other providers are unaffected.
- **Document problems** (too long, malformed output): only this import fails; split the document and retry.

| Pause Cause | How It Resumes |
|------|------|
| Service unreachable | Retried automatically every 5 minutes |
| Invalid API key / no usable model | Automatically after you update the AI settings |
| Quota exhausted | Top up, then click **Resume All** |

You can always **Resume** a single import or click **Resume All**. Once any call to a provider succeeds, every import paused because of that provider resumes automatically.

## Import List

- Grouped into **Awaiting Review / In Progress / Paused / Failed / History**, and filterable by question bank.
- Regular users see only their own imports; Super Administrators can use the "⋯" menu to view everyone's imports and reset tasks stuck in recognition.
- Deleting a completed import record keeps its saved questions and compositions.
- **Save Automatically After Recognition** doesn't block possible duplicates; they're flagged as **Possible Duplicates** in the result so you can compare and delete unwanted new questions.

## FAQ

- **Inaccurate results?** Adjust the [Prompt Templates](/en/admin/prompts) or use a stronger model; for PDFs, try **Retry with Vision**.
- **Image recognition fails?** Make sure a vision model is active and the image is clear.
- **Imports stay paused?** Follow the notice at the top of the page: top up and click **Resume All** when the quota runs out; key or model issues resume automatically after you fix the settings.
- **Stuck in recognition?** On a server, check the [Worker logs](/en/server/operations#background-worker); administrators can reset stuck tasks from the "⋯" menu. The desktop app re-queues interrupted imports after a restart.
