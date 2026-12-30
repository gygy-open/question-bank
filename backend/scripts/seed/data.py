"""开发用 seed 的静态数据。

题目 / 材料 / 组卷都用稳定的 ``key`` 标识:题目与材料写入 ``source = "seed:<key>"``,
组卷按标题判重,重复执行 seed 时据此跳过已存在的数据。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple, TypedDict, Union

DEFAULT_PASSWORD = "password"

Node = Dict[str, Any]
Inline = Union[str, Node]


# --------------------------------------------------------------------------- #
# RichDoc 小工具
# --------------------------------------------------------------------------- #
def m(latex: str) -> Node:
    return {"type": "inlineMath", "attrs": {"latex": latex}}


def blank(blank_id: str, width_em: int = 6, label: str = "") -> Node:
    attrs = {"blankId": blank_id, "widthEm": width_em}
    if label:
        attrs["label"] = label
    return {"type": "blank", "attrs": attrs}


def code(*lines: str) -> Node:
    return {"type": "codeBlock", "attrs": {"language": "python"}, "content": [{"type": "text", "text": "\n".join(lines)}]}


def p(*parts: Inline) -> Node:
    content = [{"type": "text", "text": part} if isinstance(part, str) else part for part in parts if part != ""]
    return {"type": "paragraph", "content": content} if content else {"type": "paragraph"}


def doc(*blocks: Union[Node, str]) -> Node:
    return {"type": "doc", "content": [p(b) if isinstance(b, str) else b for b in blocks]}


# --------------------------------------------------------------------------- #
# 用户与学科
# --------------------------------------------------------------------------- #
class SeedSubject(TypedDict):
    slug: str
    name: str
    description: str


class SeedUser(TypedDict):
    username: str
    full_name: str
    roles: Dict[str, str]  # subject slug -> SubjectRole value


SUBJECTS: List[SeedSubject] = [
    {"slug": "math", "name": "数学", "description": "开发示例学科"},
    {"slug": "chinese", "name": "语文", "description": "开发示例学科"},
    {"slug": "english", "name": "英语", "description": "开发示例学科"},
    {"slug": "it", "name": "信息技术", "description": "开发示例学科"},
]

USERS: List[SeedUser] = [
    {
        "username": "teacher",
        "full_name": "学科负责人",
        "roles": {"math": "manager", "chinese": "editor", "english": "viewer", "it": "manager"},
    },
    {
        "username": "editor",
        "full_name": "编辑老师",
        "roles": {"math": "editor", "chinese": "editor", "english": "editor", "it": "editor"},
    },
    {
        "username": "viewer",
        "full_name": "只读老师",
        "roles": {"math": "viewer", "chinese": "viewer", "english": "viewer", "it": "viewer"},
    },
    {"username": "outsider", "full_name": "未加入学科", "roles": {}},
]


# --------------------------------------------------------------------------- #
# 知识点树: {一级: {二级: [三级, ...]}}
# --------------------------------------------------------------------------- #
KnowledgeTree = Dict[str, Dict[str, List[str]]]

KNOWLEDGE_TREES: Dict[str, KnowledgeTree] = {
    "math": {
        "代数": {
            "方程与不等式": ["一元一次方程", "一元二次方程", "一元一次不等式"],
            "函数": ["一次函数", "二次函数", "反比例函数"],
        },
        "几何": {
            "平面几何": ["三角形", "四边形", "圆"],
            "立体几何": ["空间几何体", "空间向量"],
        },
        "概率与统计": {
            "概率": ["古典概型", "条件概率"],
            "统计": ["数据的收集与整理", "统计图表"],
        },
    },
    "chinese": {
        "积累与运用": {
            "字词": ["字音字形", "词语运用"],
            "古诗文": ["名句默写", "文言实词"],
        },
        "阅读": {
            "现代文阅读": ["信息筛选", "内容理解"],
        },
    },
    "english": {
        "语言知识": {
            "语法": ["一般现在时", "一般过去时"],
            "词汇": ["词义辨析"],
        },
        "阅读理解": {
            "细节理解": ["事实细节"],
            "推理判断": ["主旨大意"],
        },
    },
    "it": {
        "算法与程序设计": {
            "Python 基础": ["循环结构", "分支结构", "列表与字符串"],
        },
    },
}


# --------------------------------------------------------------------------- #
# 标签: {分类名: [标签名, ...]};分类名为空串表示「未分类」。每个学科都建一套。
# --------------------------------------------------------------------------- #
TAG_GROUPS: Dict[str, List[str]] = {
    "来源": ["期中考试", "期末考试", "模拟考试"],
    "年级": ["七年级", "八年级", "九年级"],
    "": ["易错题", "经典题"],
}


# --------------------------------------------------------------------------- #
# 题目
# --------------------------------------------------------------------------- #
class SeedQuestion(TypedDict, total=False):
    key: str
    q_type: str
    difficulty: int
    content: Node
    options: List[Dict[str, Any]]
    answer: Dict[str, Any]
    analysis: Node
    knowledge_points: List[str]
    tags: List[str]


class SeedStimulus(TypedDict):
    key: str
    content: Node
    questions: List[SeedQuestion]


def _options(*items: Union[str, Node]) -> List[Dict[str, Any]]:
    labels = "ABCDEFGH"
    return [
        {"id": f"opt_{labels[i].lower()}", "label": labels[i], "content": doc(item)}
        for i, item in enumerate(items)
    ]


QUESTIONS: Dict[str, List[SeedQuestion]] = {
    "math": [
        {
            "key": "math-quadratic-roots",
            "q_type": "single_choice",
            "difficulty": 2,
            "content": doc(p("方程 ", m("x^2-5x+6=0"), " 的解是（　　）")),
            "options": _options(
                p(m("x=2"), " 或 ", m("x=3")),
                p(m("x=-2"), " 或 ", m("x=-3")),
                p(m("x=1"), " 或 ", m("x=6")),
                p(m("x=-1"), " 或 ", m("x=-6")),
            ),
            "answer": {"kind": "single_choice", "correct": "opt_a"},
            "analysis": doc(p("因式分解得 ", m("(x-2)(x-3)=0"), "，所以 ", m("x=2"), " 或 ", m("x=3"), "。")),
            "knowledge_points": ["一元二次方程"],
            "tags": ["期中考试", "九年级"],
        },
        {
            "key": "math-increasing-functions",
            "q_type": "multiple_choice",
            "difficulty": 3,
            "content": doc(p("下列函数中，在 ", m("(0,+\\infty)"), " 上单调递增的有（　　）")),
            "options": _options(
                p(m("y=2x+1")),
                p(m("y=-\\dfrac{1}{x}")),
                p(m("y=x^2")),
                p(m("y=-x+3")),
            ),
            "answer": {"kind": "multiple_choice", "correct": ["opt_a", "opt_b", "opt_c"], "grading": "partial"},
            "analysis": doc("一次函数斜率为正时递增；反比例函数系数为负时在第一象限递增；二次函数在对称轴右侧递增。"),
            "knowledge_points": ["一次函数", "二次函数", "反比例函数"],
            "tags": ["易错题"],
        },
        {
            "key": "math-triangle-angle-sum",
            "q_type": "true_false",
            "difficulty": 1,
            "content": doc(p("任意三角形的内角和都等于 ", m("180^\\circ"), "。")),
            "answer": {"kind": "true_false", "correct": True},
            "knowledge_points": ["三角形"],
            "tags": ["七年级", "经典题"],
        },
        {
            "key": "math-parabola-vertex",
            "q_type": "fill_in_the_blank",
            "difficulty": 2,
            "content": doc(p("二次函数 ", m("y=x^2-4x+3"), " 的顶点坐标是 ", blank("blk_1"), "。")),
            "answer": {
                "kind": "fill_in_the_blank",
                "blanks": [{"id": "blk_1", "accept": [doc(p(m("(2,-1)")))], "match": "ignore_space"}],
            },
            "analysis": doc(p("配方得 ", m("y=(x-2)^2-1"), "。")),
            "knowledge_points": ["二次函数"],
            "tags": ["期末考试", "九年级"],
        },
        {
            "key": "math-linear-inequality",
            "q_type": "free_response",
            "difficulty": 2,
            "content": doc(p("解不等式 ", m("2x-3>5"), "，并把解集表示在数轴上。")),
            "answer": {
                "kind": "free_response",
                "reference": doc(p("移项得 ", m("2x>8"), "，所以 ", m("x>4"), "。数轴上在 4 处画空心圆点，向右画线。")),
            },
            "knowledge_points": ["一元一次不等式"],
            "tags": ["七年级"],
        },
        {
            "key": "math-dice-probability",
            "q_type": "single_choice",
            "difficulty": 2,
            "content": doc("抛掷一枚质地均匀的骰子，朝上一面的点数是偶数的概率为（　　）"),
            "options": _options(p(m("\\dfrac{1}{6}")), p(m("\\dfrac{1}{3}")), p(m("\\dfrac{1}{2}")), p(m("\\dfrac{2}{3}"))),
            "answer": {"kind": "single_choice", "correct": "opt_c"},
            "knowledge_points": ["古典概型"],
            "tags": ["模拟考试"],
        },
    ],
    "chinese": [
        {
            "key": "chinese-typo",
            "q_type": "single_choice",
            "difficulty": 2,
            "content": doc("下列词语中，没有错别字的一项是（　　）"),
            "options": _options("迫不急待", "再接再厉", "一愁莫展", "谈笑风声"),
            "answer": {"kind": "single_choice", "correct": "opt_b"},
            "analysis": doc("A 应为「迫不及待」，C 应为「一筹莫展」，D 应为「谈笑风生」。"),
            "knowledge_points": ["字音字形"],
            "tags": ["易错题", "八年级"],
        },
        {
            "key": "chinese-analects",
            "q_type": "fill_in_the_blank",
            "difficulty": 1,
            "content": doc(p("补写名句：学而不思则罔，", blank("blk_1", 8), "。（《论语》）")),
            "answer": {"kind": "fill_in_the_blank", "blanks": [{"id": "blk_1", "accept": [doc("思而不学则殆")]}]},
            "knowledge_points": ["名句默写"],
            "tags": ["七年级", "经典题"],
        },
        {
            "key": "chinese-classical-word",
            "q_type": "true_false",
            "difficulty": 2,
            "content": doc("「温故而知新」中的「故」意思是「旧的知识」。"),
            "answer": {"kind": "true_false", "correct": True},
            "knowledge_points": ["文言实词"],
            "tags": ["期中考试"],
        },
    ],
    "english": [
        {
            "key": "english-present-simple",
            "q_type": "single_choice",
            "difficulty": 1,
            "content": doc("She ____ to school by bike every day."),
            "options": _options("go", "goes", "going", "went"),
            "answer": {"kind": "single_choice", "correct": "opt_b"},
            "analysis": doc("every day 表示经常性动作，主语为第三人称单数，用 goes。"),
            "knowledge_points": ["一般现在时"],
            "tags": ["七年级"],
        },
        {
            "key": "english-past-simple",
            "q_type": "fill_in_the_blank",
            "difficulty": 2,
            "content": doc(p("We ", blank("blk_1"), " (visit) the museum last weekend.")),
            "answer": {
                "kind": "fill_in_the_blank",
                "blanks": [{"id": "blk_1", "accept": [doc("visited")], "match": "ignore_case"}],
            },
            "knowledge_points": ["一般过去时"],
            "tags": ["期末考试"],
        },
        {
            "key": "english-word-matching",
            "q_type": "option_matching",
            "difficulty": 1,
            "content": doc(
                p("Match the words with their meanings."),
                p("1. library ", blank("slot_1", 3), "　2. kitchen ", blank("slot_2", 3), "　3. hospital ", blank("slot_3", 3)),
            ),
            "options": _options("医院", "图书馆", "厨房", "操场"),
            "answer": {
                "kind": "option_matching",
                "slots": [
                    {"id": "slot_1", "correct": "opt_b"},
                    {"id": "slot_2", "correct": "opt_c"},
                    {"id": "slot_3", "correct": "opt_a"},
                ],
            },
            "knowledge_points": ["词义辨析"],
            "tags": ["七年级"],
        },
    ],
    # 覆盖代码缩进、代码里的方框与带序号横线、正文里带序号的填空。
    "it": [
        {
            "key": "it-code-box",
            "q_type": "single_choice",
            "difficulty": 2,
            "content": doc(
                p("下列程序用于求列表中所有偶数的和，方框处应填入的语句是（　　）"),
                code(
                    "nums = [3, 8, 5, 12]",
                    "total = 0",
                    "for n in nums:",
                    "    if n % 2 == 0:",
                    "        ┌────────────┐",
                    "        │            │",
                    "        └────────────┘",
                    "print(total)",
                ),
            ),
            "options": _options("total = n", "total += n", "total += 1", "n += total"),
            "answer": {"kind": "single_choice", "correct": "opt_b"},
            "knowledge_points": ["循环结构", "分支结构"],
        },
        {
            "key": "it-range-blank",
            "q_type": "fill_in_the_blank",
            "difficulty": 1,
            "content": doc(p("表达式 len(range(1, 10, 2)) 的值是 ", blank("blk_1", 6, "①"), "。")),
            "answer": {
                "kind": "fill_in_the_blank",
                "blanks": [{"id": "blk_1", "accept": [doc("5")]}],
            },
            "knowledge_points": ["循环结构"],
            "tags": ["易错题"],
        },
        {
            "key": "it-longest-run",
            "q_type": "free_response",
            "difficulty": 4,
            "content": doc(
                p("函数 longest_run(s) 返回字符串 s 中相同字符连续出现的最大次数，请在划线处填入合适的代码。"),
                code(
                    "def longest_run(s):",
                    "    best = count = 0",
                    "    for i in range(len(s)):",
                    "        if i > 0 and ______①______:",
                    "            count += 1",
                    "        else:",
                    "            count = 1  # 当前字符与前一个字符不同（或是第一个字符）时，从 1 开始重新计数",
                    "        if count > best:",
                    "            ______②______",
                    "    return best",
                ),
            ),
            "answer": {"kind": "free_response", "reference": doc(code("s[i] == s[i - 1]", "best = count"))},
            "knowledge_points": ["列表与字符串", "循环结构"],
            "tags": ["经典题"],
        },
    ],
}


# --------------------------------------------------------------------------- #
# 材料(题组)
# --------------------------------------------------------------------------- #
STIMULI: Dict[str, List[SeedStimulus]] = {
    "chinese": [
        {
            "key": "chinese-reading-garden",
            "content": doc(
                p("阅读下面的文字，完成后面的题目。"),
                p("　　清晨，校园里的小花园格外安静。露珠挂在草尖上，阳光一照，闪闪发亮。"
                  "管理花园的李师傅总是第一个到，他弯着腰，一株一株地查看月季的新芽，"
                  "遇到被虫咬过的叶子，就轻轻剪下来放进口袋。有同学问他为什么不直接扔在地上，"
                  "他笑着说：「花园干净了，来的人心里也干净。」"),
            ),
            "questions": [
                {
                    "key": "chinese-reading-garden-q1",
                    "q_type": "single_choice",
                    "difficulty": 2,
                    "content": doc("李师傅把剪下的叶子放进口袋，主要是为了（　　）"),
                    "options": _options("留着做标本", "保持花园整洁", "防止同学踩到", "拿回家喂兔子"),
                    "answer": {"kind": "single_choice", "correct": "opt_b"},
                    "knowledge_points": ["信息筛选"],
                },
                {
                    "key": "chinese-reading-garden-q2",
                    "q_type": "free_response",
                    "difficulty": 3,
                    "content": doc("结合文章，谈谈你对「花园干净了，来的人心里也干净」这句话的理解。"),
                    "answer": {
                        "kind": "free_response",
                        "reference": doc("环境会影响人的心情，整洁的环境让人心情舒畅；也体现了李师傅认真负责、为他人着想的品质。"),
                    },
                    "knowledge_points": ["内容理解"],
                },
            ],
        }
    ],
    "english": [
        {
            "key": "english-reading-tom",
            "content": doc(
                p("Read the passage and answer the questions."),
                p("Tom gets up at six every morning. He reads English for half an hour before breakfast. "
                  "Then he walks to school with his sister Lucy. After school, Tom often plays football "
                  "with his friends. He thinks sport makes him healthy and happy."),
            ),
            "questions": [
                {
                    "key": "english-reading-tom-q1",
                    "q_type": "single_choice",
                    "difficulty": 1,
                    "content": doc("How does Tom go to school?"),
                    "options": _options("By bus.", "By bike.", "On foot.", "By car."),
                    "answer": {"kind": "single_choice", "correct": "opt_c"},
                    "knowledge_points": ["事实细节"],
                },
                {
                    "key": "english-reading-tom-q2",
                    "q_type": "true_false",
                    "difficulty": 1,
                    "content": doc("Tom reads English after breakfast."),
                    "answer": {"kind": "true_false", "correct": False},
                    "knowledge_points": ["事实细节"],
                },
            ],
        }
    ],
}


# --------------------------------------------------------------------------- #
# 组卷: sections 为 (大题标题, 题目/材料 key 列表);材料 key 以 "stimulus:" 开头
# --------------------------------------------------------------------------- #
STIMULUS_PREFIX = "stimulus:"


class SeedComposition(TypedDict):
    title: str
    description: Optional[str]
    sections: List[Tuple[str, List[str]]]


COMPOSITIONS: Dict[str, List[SeedComposition]] = {
    "math": [
        {
            "title": "【示例】九年级数学单元测试",
            "description": "开发 seed 生成的示例组卷",
            "sections": [
                ("一、选择题", ["math-quadratic-roots", "math-increasing-functions", "math-dice-probability"]),
                ("二、判断与填空", ["math-triangle-angle-sum", "math-parabola-vertex"]),
                ("三、解答题", ["math-linear-inequality"]),
            ],
        }
    ],
    "chinese": [
        {
            "title": "【示例】语文基础与阅读练习",
            "description": "开发 seed 生成的示例组卷",
            "sections": [
                ("一、积累与运用", ["chinese-typo", "chinese-analects", "chinese-classical-word"]),
                ("二、现代文阅读", ["stimulus:chinese-reading-garden"]),
            ],
        }
    ],
    "english": [
        {
            "title": "【示例】英语综合练习",
            "description": "开发 seed 生成的示例组卷",
            "sections": [
                ("Part I Grammar & Vocabulary", ["english-present-simple", "english-past-simple", "english-word-matching"]),
                ("Part II Reading", ["stimulus:english-reading-tom"]),
            ],
        }
    ],
    "it": [
        {
            "title": "【示例】Python 程序设计练习",
            "description": "开发 seed 生成的示例组卷",
            "sections": [
                ("一、选择与填空", ["it-code-box", "it-range-blank"]),
                ("二、程序填空", ["it-longest-run"]),
            ],
        }
    ],
}

SCORE_BY_TYPE: Dict[str, int] = {
    "single_choice": 3,
    "multiple_choice": 4,
    "true_false": 2,
    "fill_in_the_blank": 3,
    "option_matching": 3,
    "free_response": 10,
}


# --------------------------------------------------------------------------- #
# 教学闭环: 名册 / 任务 / 成绩(全部归属示例组卷所在的团队空间)
# --------------------------------------------------------------------------- #
# 一名学生在整份卷子上的得分,按 COMPOSITIONS 中的题目顺序排列;None 表示该题尚未录分。
ScoreRow = List[Optional[int]]


class SeedStudent(TypedDict):
    student_no: str
    name: str


class SeedSession(TypedDict):
    name: str
    purpose: str  # exam / homework
    classrooms: List[str]  # 班级名,按顺序展开受众
    students: List[str]  # 额外指定的学号(未被班级覆盖时显示为“未分班”)
    scores: Dict[str, ScoreRow]  # 学号 -> 得分;未列出的学生不录分
    finalize: bool  # 录分后是否“完成批改”


class SeedHomework(TypedDict):
    """题目不在系统里的作业:只有题目编号,记谁错了哪题。"""

    name: str
    classrooms: List[str]
    labels: List[str]  # 题目编号
    knowledge_points: List[str]  # 标在全部题目上的知识点(取 ASSESSMENT_PAPER 所在学科)
    # 学号 -> (做错的题, 半对的题),其余算对;未列出的学生还没批。
    marks: Dict[str, Tuple[List[str], List[str]]]
    not_submitted: List[str]  # 未交的学号


# 布置用的示例组卷: (学科 slug, 组卷标题),须与 COMPOSITIONS 中的条目一致。
ASSESSMENT_PAPER: Tuple[str, str] = ("math", "【示例】九年级数学单元测试")

STUDENTS: List[SeedStudent] = [
    {"student_no": "S2026001", "name": "陈思远"},
    {"student_no": "S2026002", "name": "林雨桐"},
    {"student_no": "S2026003", "name": "王子轩"},
    {"student_no": "S2026004", "name": "赵一诺"},
    {"student_no": "S2026005", "name": "刘浩然"},
    {"student_no": "S2026006", "name": "周欣怡"},
    {"student_no": "S2026007", "name": "吴俊杰"},
    {"student_no": "S2026008", "name": "郑佳琪"},
    {"student_no": "S2026009", "name": "孙浩宇"},
    {"student_no": "S2026010", "name": "何梓涵"},
    {"student_no": "S2026011", "name": "黄嘉明"},
    {"student_no": "S2026012", "name": "徐静雯"},
]

# 班级名 -> 成员学号。S2026006 同时在两个班,用于演示多班布置时的受众去重;
# S2026012 不属于任何班级,只能通过“指定学生”布置。
CLASSROOMS: Dict[str, List[str]] = {
    "【示例】九年级(1)班": ["S2026001", "S2026002", "S2026003", "S2026004", "S2026005", "S2026006"],
    "【示例】九年级(2)班": ["S2026006", "S2026007", "S2026008", "S2026009", "S2026010", "S2026011"],
}

# 三个任务分别停在“已完成批改 / 录分中 / 未录分”。第一个任务新建评测,其余复用同一份定稿再布置。
# 每题满分依次为 3 / 4 / 3 / 2 / 3 / 10,共 25 分。
SESSIONS: List[SeedSession] = [
    {
        # 两班联考:1 班整体好于 2 班,多选题(函数)与解答题(不等式)是共同薄弱点。
        "name": "【示例】单元测试 · 两班联考",
        "purpose": "exam",
        "classrooms": ["【示例】九年级(1)班", "【示例】九年级(2)班"],
        "students": [],
        "scores": {
            "S2026001": [3, 4, 3, 2, 3, 10],
            "S2026002": [3, 4, 3, 2, 3, 8],
            "S2026003": [3, 2, 3, 2, 0, 7],
            "S2026004": [3, 2, 3, 2, 3, 9],
            "S2026005": [0, 2, 3, 2, 3, 6],
            "S2026006": [3, 0, 3, 2, 3, 8],
            "S2026007": [3, 2, 0, 2, 0, 5],
            "S2026008": [3, 0, 3, 2, 3, 6],
            "S2026009": [0, 0, 3, 0, 0, 3],
            "S2026010": [3, 2, 3, 2, 0, 4],
            "S2026011": [0, 2, 0, 2, 3, 5],
        },
        "finalize": True,
    },
    {
        # 单班作业:3 人录完、1 人只录了选择题、其余未录。
        "name": "【示例】课后作业 · 九年级(2)班",
        "purpose": "homework",
        "classrooms": ["【示例】九年级(2)班"],
        "students": [],
        "scores": {
            "S2026006": [3, 4, 3, 2, 3, 9],
            "S2026007": [3, 2, 3, 2, 3, 7],
            "S2026008": [3, 2, 3, 2, 3, 8],
            "S2026009": [3, 0, 3, None, None, None],
        },
        "finalize": False,
    },
    {
        # 个别辅导:只指定学生,尚未录分。
        "name": "【示例】个别辅导练习",
        "purpose": "homework",
        "classrooms": [],
        "students": ["S2026009", "S2026011", "S2026012"],
        "scores": {},
        "finalize": False,
    },
]

HOMEWORK: List[SeedHomework] = [
    {
        # 练习册作业:4 人已批、1 人未交、1 人还没批;第 3 题错得最多。
        "name": "【示例】练习册 P23 · 九年级(1)班",
        "classrooms": ["【示例】九年级(1)班"],
        "labels": ["1", "2", "3", "4", "5", "6", "7(1)", "7(2)"],
        "knowledge_points": ["二次函数"],
        "marks": {
            "S2026001": ([], []),
            "S2026002": (["3"], []),
            "S2026003": (["3", "7(2)"], ["5"]),
            "S2026004": (["7(2)"], ["3"]),
        },
        "not_submitted": ["S2026005"],
    },
]


class SeedRecognition(TypedDict, total=False):
    """一名学生的 AI 阅卷状态。题号 Q1… 按 ASSESSMENT_PAPER 的题目顺序。"""

    readings: Dict[str, Dict[str, Any]]  # 题号 -> 识别结果(AnswerReading 字段),未列出的题按 CORRECT_READINGS
    written: Dict[str, str]  # 照片上实际写的内容,与识别结果不同时填写
    failed: str  # 识别失败的原因码(RecognitionError),不产生建议分
    confirm: bool  # 识别后一键确认这名学生
    corrections: Dict[str, Dict[str, Any]]  # 题号 -> 老师更正后的作答(AnswerContent)
    regrades: Dict[str, int]  # 题号 -> 老师直接改的分数(不改作答)


class SeedAiGrading(TypedDict):
    name: str
    classroom: str
    students: Dict[str, SeedRecognition]


# 示例卷全对时的识别结果;解答题的分数与理由由模型给出。
CORRECT_READINGS: Dict[str, Dict[str, Any]] = {
    "Q1": {"choices": ["A"]},
    "Q2": {"choices": ["A", "B", "C"]},
    "Q3": {"choices": ["C"]},
    "Q4": {"choices": ["√"]},
    "Q5": {"parts": ["(2,-1)"]},
    "Q6": {"answer": "2x > 8, x > 4", "score": 10, "reason": "步骤完整，数轴表示正确"},
}

# 开启了 AI 阅卷的作业:识别结果直接写入(不调用 AI 服务),各学生停在批改页的不同状态。
AI_GRADING: SeedAiGrading = {
    "name": "【示例】AI 阅卷 · 九年级(1)班",
    "classroom": "【示例】九年级(1)班",
    "students": {
        # 识别完还没确认:可逐题采纳,或一键确认。
        "S2026001": {
            "readings": {"Q6": {"answer": "2x > 8, x > 4", "score": 9, "reason": "数轴上 4 处应画空心圆点"}},
        },
        # 已一键确认:作答仍可回看。
        "S2026002": {
            "readings": {
                "Q2": {"choices": ["A", "C"]},
                "Q3": {"choices": ["B"]},
                "Q6": {"answer": "2x > 8, x > 4", "score": 8, "reason": "缺少数轴表示"},
            },
            "confirm": True,
        },
        # AI 认错后老师更正作答并自动改分:第 1 题 A 认成 D;第 5 题漏了负号,需单独处理。
        "S2026003": {
            "readings": {
                "Q1": {"choices": ["D"]},
                "Q5": {"parts": ["(2,1)"]},
                "Q6": {"answer": "2x > 8, x > 4", "score": 7, "reason": "移项后未写出解集"},
            },
            "written": {"Q1": "A", "Q5": "(2,-1)"},
            "confirm": True,
            "corrections": {"Q1": {"choices": ["A"]}, "Q5": {"parts": ["(2,-1)"]}},
        },
        # 老师只改了分、没改作答:第 3 题 C 认成 B,批改页提示核对作答。
        "S2026004": {
            "readings": {"Q3": {"choices": ["B"]}},
            "written": {"Q3": "C"},
            "confirm": True,
            "regrades": {"Q3": 3},
        },
        # 需要单独处理:看不清、没找到作答、AI 把握不大。
        "S2026005": {
            "readings": {
                "Q2": {"state": "unreadable", "choices": []},
                "Q5": {"state": "blank", "parts": []},
                "Q6": {"answer": "2x > 5 + 3, x > 4", "score": 6, "reason": "字迹潦草，过程难以辨认", "confidence": "low"},
            },
            "written": {"Q2": "A?C", "Q5": ""},
        },
        # 识别失败:可重新识别或直接人工打分。
        "S2026006": {"failed": "bad_output"},
    },
}
