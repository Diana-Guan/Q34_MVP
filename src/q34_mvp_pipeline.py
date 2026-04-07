"""MVP pipeline for AST and labeling.

Scope:
Step2.3/S0.Ex10
x = a sin(theta)

Step2.3/S0.Ex11
sqrt(a^2 - x^2) = sqrt(a^2 - (a sin(theta))^2)

Step2.4/S0.Ex12
(a sin(theta))^2 = a^2 (sin(theta))^2
sqrt(a^2 - (a sin(theta))^2) = sqrt(a^2 - a^2 (sin(theta))^2)
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

# lxml is the python library to read the ContentML tree.
from lxml import etree

from xml_loader import NS, load_tree

# This stores the MathML namespace. ContentML tags like m:math, m:apply, m:ci, m:cn are not plain tag names. 
# The parser needs the namespace to find the correct elements.
MATHML_NS = NS["m"]


@dataclass
class ASTNode:
    # What the node represents.
    kind: str
    # Used when a node has a direct stored value, like ASTNode(kind="number", value="2")
    value: str | None = None
    children: list["ASTNode"] | None = None

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {"kind": self.kind}
        if self.value is not None:
            payload["value"] = self.value
        payload["children"] = [child.to_dict() for child in self.children or []]
        return payload


@dataclass
class Label:
    id: str
    evidence: list[str]

    def to_dict(self) -> dict[str, object]:
        return {"id": self.id, "evidence": self.evidence}

# records:
# which step it is
# where it came from in the XML
# what the math structure is
# what labels were assigned
@dataclass
class StepRecord:
    # A unique ID for this step in the MVP dataset.
    step_id: str
    # Where the step came from in the original XML.
    source_equation_id: str
    # Explanation of what the step is supposed to represent, helps a human quickly understand the step without decoding the tree
    description: str
    # Stores the parsed expression tree for the step.
    ast: ASTNode
    structural_labels: list[str]
    # Ontology label
    step_labels: list[Label]

    def to_dict(self) -> dict[str, object]:
        return {
            "step_id": self.step_id,
            "source_equation_id": self.source_equation_id,
            "description": self.description,
            "ast": self.ast.to_dict(),
            "structural_labels": self.structural_labels,
            "step_labels": [label.to_dict() for label in self.step_labels],
        }

# Removes the namespace part from an XML tag
def local_name(tag: str) -> str:
    if tag.startswith("{"):
        return tag.split("}", 1)[1]
    return tag

# Strips whitespace from XML text content.
def normalize_symbol(text: str | None) -> str:
    if text is None:
        return ""
    return text.strip()

# Gets the main semantic expression under m:semantics.
def first_semantic_child(math_element: etree._Element) -> etree._Element:
    semantics = math_element.find(f"{{{MATHML_NS}}}semantics")
    if semantics is None or len(semantics) == 0:
        raise ValueError("Expected m:semantics with a semantic child")
    return semantics[0]

# Parse the operator from an m:apply node. 
def parse_operator(node: etree._Element) -> str:
    name = local_name(node.tag)
    if name == "csymbol":
        text = normalize_symbol(node.text)
        if text == "superscript":
            return "power"
        return text or "csymbol"
    return name

# Recursively converts XML nodes into ASTNode objects.
def parse_mathml(node: etree._Element) -> ASTNode:
    name = local_name(node.tag)

    if name == "ci":
        return ASTNode(kind="identifier", value=normalize_symbol(node.text))

    if name == "cn":
        return ASTNode(kind="number", value=normalize_symbol(node.text))

    if name == "cerror":
        return ASTNode(kind="error", children=[parse_mathml(child) for child in node])

    if name == "matrix":
        return ASTNode(kind="matrix", children=[parse_mathml(child) for child in node])

    if name == "matrixrow":
        return ASTNode(kind="matrix_row", children=[parse_mathml(child) for child in node])

    if name == "apply":
        children = list(node)
        operator = parse_operator(children[0])
        return ASTNode(
            kind=operator,
            children=[parse_mathml(child) for child in children[1:]],
        )

    if len(node) == 0:
        return ASTNode(kind=name)

    return ASTNode(kind=name, children=[parse_mathml(child) for child in node])

# Walks through the AST and collects all node kinds used in the steps.
def collect_structural_labels(node: ASTNode) -> list[str]:
    labels: set[str] = set()

    def visit(current: ASTNode) -> None:
        labels.add(current.kind.upper())
        for child in current.children or []:
            visit(child)

    visit(node)
    return sorted(labels)

# Find specific math nodes we want to use for the MVP steps by their XML ID.
def find_math_by_id(root: etree._Element, math_id: str) -> etree._Element:
    math_nodes = root.xpath(f'.//ltx:Math[@xml:id="{math_id}"]', namespaces=NS)
    if not math_nodes:
        raise ValueError(f"Could not find Math node {math_id}")
    math_node = math_nodes[0]
    contentml = math_node.find("m:math", namespaces=NS)
    if contentml is None:
        raise ValueError(f"{math_id} has no ContentML subtree")
    return contentml

# Rurns that raw XML into our Python AST
def parse_math_root(math_element: etree._Element) -> ASTNode:
    return parse_mathml(first_semantic_child(math_element))

# Handles the special case of S0.Ex12 because it is stored as a matrix with two rows in xml, and we want to extract the equations from each row for separate labeling.
def extract_ex12_row_equations(root: ASTNode) -> tuple[ASTNode, ASTNode]:
    if root.kind != "matrix" or not root.children or len(root.children) < 3:
        raise ValueError("S0.Ex12 did not match the expected matrix shape")

    row2 = root.children[1]
    row3 = root.children[2]
    if row2.kind != "matrix_row" or row3.kind != "matrix_row":
        raise ValueError("S0.Ex12 rows were not parsed as matrix_row nodes")
    if not row2.children or not row3.children:
        raise ValueError("S0.Ex12 matrix rows were empty")

    row2_equation = row2.children[-1]
    row3_equation = row3.children[-1]
    return row2_equation, row3_equation

# Check whether an AST node matches a specific shape
def is_identifier(node: ASTNode, value: str) -> bool:
    return node.kind == "identifier" and node.value == value


def is_number(node: ASTNode, value: str) -> bool:
    return node.kind == "number" and node.value == value


def is_sin_theta(node: ASTNode) -> bool:
    return (
        node.kind == "sin"
        and node.children is not None
        and len(node.children) == 1
        and is_identifier(node.children[0], "𝜃")
    )


def is_power(node: ASTNode, exponent: str | None = None) -> bool:
    if node.kind != "power" or not node.children or len(node.children) != 2:
        return False
    if exponent is not None and not is_number(node.children[1], exponent):
        return False
    return True


def is_times_of_a_and_sin(node: ASTNode) -> bool:
    return (
        node.kind == "times"
        and node.children is not None
        and len(node.children) == 2
        and is_identifier(node.children[0], "𝑎")
        and is_sin_theta(node.children[1])
    )


def label_ex10(ast: ASTNode) -> list[Label]:
    if (
        ast.kind == "eq"
        and ast.children
        and len(ast.children) == 2
        and is_identifier(ast.children[0], "𝑥")
        and is_times_of_a_and_sin(ast.children[1])
    ):
        return [
            Label(
                id="TRIG_SUBSTITUTION",
                evidence=["The step introduces the substitution x = a sin(theta)."],
            )
        ]
    return []


def label_ex11(ast: ASTNode) -> list[Label]:
    if (
        ast.kind == "eq"
        and ast.children
        and len(ast.children) == 2
        and ast.children[0].kind == "root"
        and ast.children[1].kind == "root"
    ):
        return [
            Label(
                id="SUBSTITUTION_APPLIED",
                evidence=["The radical expression replaces x with a sin(theta)."],
            )
        ]
    return []


def label_ex12_row2(ast: ASTNode) -> list[Label]:
    if (
        ast.kind == "eq"
        and ast.children
        and len(ast.children) == 2
        and is_power(ast.children[0], exponent="2")
        and ast.children[0].children
        and is_times_of_a_and_sin(ast.children[0].children[0])
        and ast.children[1].kind == "times"
    ):
        return [
            Label(
                id="POWER_OF_A_PRODUCT",
                evidence=["(a sin(theta))^2 is rewritten as a^2 (sin(theta))^2."],
            )
        ]
    return []


def label_ex12_row3(ast: ASTNode) -> list[Label]:
    labels: list[Label] = []
    if ast.kind == "eq" and ast.children and len(ast.children) == 2:
        labels.append(
            Label(
                id="ALGEBRAIC_SIMPLIFICATION",
                evidence=["The expression inside the radical is rewritten into a factored product form."],
            )
        )
        labels.append(
            Label(
                id="POWER_OF_A_PRODUCT",
                evidence=["The rewrite uses the product power rule inside the radical."],
            )
        )
    return labels


def build_q34_mvp_steps(root: etree._Element) -> list[StepRecord]:
    ex10_ast = parse_math_root(find_math_by_id(root, "S0.Ex10.m1"))
    ex11_ast = parse_math_root(find_math_by_id(root, "S0.Ex11X.m3"))
    ex12_root_ast = parse_math_root(find_math_by_id(root, "S0.Ex12.m1"))
    ex12_row2_ast, ex12_row3_ast = extract_ex12_row_equations(ex12_root_ast)

    return [
        StepRecord(
            step_id="Q34_STEP_1",
            source_equation_id="S0.Ex10",
            description="Introduce the trig substitution x = a sin(theta).",
            ast=ex10_ast,
            structural_labels=collect_structural_labels(ex10_ast),
            step_labels=label_ex10(ex10_ast),
        ),
        StepRecord(
            step_id="Q34_STEP_2",
            source_equation_id="S0.Ex11X",
            description="Apply the substitution to the radical sqrt(a^2 - x^2).",
            ast=ex11_ast,
            structural_labels=collect_structural_labels(ex11_ast),
            step_labels=label_ex11(ex11_ast),
        ),
        StepRecord(
            step_id="Q34_STEP_3",
            source_equation_id="S0.Ex12",
            description="Rewrite (a sin(theta))^2 using the power-of-a-product rule.",
            ast=ex12_row2_ast,
            structural_labels=collect_structural_labels(ex12_row2_ast),
            step_labels=label_ex12_row2(ex12_row2_ast),
        ),
        StepRecord(
            step_id="Q34_STEP_4",
            source_equation_id="S0.Ex12",
            description="Simplify the substituted radical using the same rewrite inside the root.",
            ast=ex12_row3_ast,
            structural_labels=collect_structural_labels(ex12_row3_ast),
            step_labels=label_ex12_row3(ex12_row3_ast),
        ),
    ]


def build_output_payload(steps: list[StepRecord], input_path: Path) -> dict[str, object]:
    return {
        "source_file": str(input_path),
        "scope": {
            "equations": ["S0.Ex10", "S0.Ex11X", "S0.Ex12"],
            "notes": "Minimal Q34 MVP focused on trig substitution and follow-up rewrites.",
        },
        "steps": [step.to_dict() for step in steps],
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the minimal Q34 AST + labeling MVP.")
    parser.add_argument(
        "--input",
        default=str(Path(__file__).resolve().parent.parent / "data" / "input" / "Q34_Version3_mathonly.xml"),
        help="Combined Q34 XML file.",
    )
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent.parent / "data" / "output" / "q34_mvp_labels.json"),
        help="JSON file to write the MVP output.",
    )
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    tree = load_tree(input_path)
    root = tree.getroot()
    steps = build_q34_mvp_steps(root)
    payload = build_output_payload(steps, input_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"Wrote {len(steps)} MVP steps to {output_path}")


if __name__ == "__main__":
    main()
