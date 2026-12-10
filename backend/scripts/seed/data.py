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


def blank(blank_id: str, width_em: int = 6) -> Node:
    return {"type": "blank", "attrs": {"blankId": blank_id, "widthEm": width_em}}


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
]

USERS: List[SeedUser] = [
    {
        "username": "teacher",
        "full_name": "学科负责人",
        "roles": {"math": "manager", "chinese": "editor", "english": "viewer"},
    },
    {
        "username": "editor",
        "full_name": "编辑老师",
        "roles": {"math": "editor", "chinese": "editor", "english": "editor"},
    },
    {
        "username": "viewer",
        "full_name": "只读老师",
        "roles": {"math": "viewer", "chinese": "viewer", "english": "viewer"},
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
}

SCORE_BY_TYPE: Dict[str, int] = {
    "single_choice": 3,
    "multiple_choice": 4,
    "true_false": 2,
    "fill_in_the_blank": 3,
    "option_matching": 3,
    "free_response": 10,
}
