"""Restricted symbolic mathematics in a time-bounded, isolated Python process."""
import ast
import json
from pathlib import Path
import re
import subprocess
import sys


_COMMAND = re.compile(r"^(?:please\s+)?(differentiate|derivative of|integrate|integral of|solve|simplify|factor|expand|evaluate)\s+(.+?)[?]?$", re.I)


def requested(question):
    match = _COMMAND.fullmatch(question.strip())
    if not match:
        return None
    operation, expression = match.groups()
    operation = {"derivative of": "differentiate", "integral of": "integrate"}.get(operation.lower(), operation.lower())
    expression, _, variable = re.split(r"\s+(with respect to|wrt|for)\s+", expression, maxsplit=1, flags=re.I) if re.search(r"\s+(with respect to|wrt|for)\s+", expression, re.I) else (expression, "", "x")
    variable = variable.strip().lower()
    # Ordinary requests like "solve this problem" belong to the conversational model.
    names = re.findall(r"[A-Za-z]+", expression)
    allowed = {"x", "y", "z", "sin", "cos", "tan", "exp", "log", "sqrt", "pi", "e"}
    if not expression or any(name not in allowed for name in names) or variable not in {"x", "y", "z"}:
        return None
    if not re.search(r"[0-9xyz]", expression) and not names:
        return None
    return dict(operation=operation, expression=expression.strip(), variable=variable)


def solve(request):
    try:
        outcome = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve())],
                                 input=json.dumps(request), capture_output=True, text=True, timeout=10)
        if outcome.returncode != 0:
            raise ValueError("The local symbolic engine is unavailable.")
        data = json.loads(outcome.stdout)
        if not data.get("ok"):
            raise ValueError(data.get("error", "Unsupported symbolic expression."))
        return data
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Symbolic calculation exceeded its 10-second limit.") from exc


def answer(request):
    try:
        data = solve(request)
        text = data["result"]
        if request["operation"] == "integrate":
            text += " + C"
        steps = data["steps"]
        return dict(answer="**Result:** " + text + "\n\n" + "\n".join("- " + line for line in steps),
                    task_type="general", model_name="ATLAS Math", symbolic=data,
                    reliability=dict(status="calculated", flags=[], review="not_requested",
                                     reviewer=None, basis="Restricted local symbolic calculation"))
    except (ValueError, OSError, TypeError, KeyError) as exc:
        return dict(answer=str(exc) + " Use explicit multiplication such as 2*x and variables x, y or z.",
                    task_type="general", model_name="ATLAS Math",
                    reliability=dict(status="needs_attention", flags=["Calculation unavailable"], review="not_requested",
                                     reviewer=None, basis="No symbolic result was produced"))


def compute(request):
    import sympy as sp

    op, source, variable = (request[key] for key in ("operation", "expression", "variable"))
    if op not in ("differentiate", "integrate", "solve", "simplify", "factor", "expand", "evaluate") or variable not in ("x", "y", "z"):
        raise ValueError("Unsupported operation or variable.")
    if not isinstance(source, str) or not 1 <= len(source) <= 180:
        raise ValueError("Enter a symbolic expression of up to 180 characters.")
    symbols = dict(zip(("x", "y", "z"), sp.symbols("x y z")))
    var = symbols[variable]
    names = {**symbols, "pi": sp.pi, "e": sp.E}
    functions = {name: getattr(sp, name) for name in ("sin", "cos", "tan", "exp", "log", "sqrt")}

    def parse(text):
        tree = ast.parse(text.strip().replace("^", "**"), mode="eval")
        if sum(1 for _ in ast.walk(tree)) > 70:
            raise ValueError("Expression is too complex.")
        def visit(node):
            value = convert(node)
            if value.has(sp.zoo, sp.nan, sp.oo, -sp.oo) or sp.count_ops(value) > 150:
                raise ValueError("Undefined or overly complex expression.")
            for number in value.atoms(sp.Rational):
                if max(abs(int(number.p)).bit_length(), abs(int(number.q)).bit_length()) > 512:
                    raise ValueError("Number exceeds symbolic calculation limit.")
            for power in value.atoms(sp.Pow):
                if power.exp.is_Integer and abs(power.exp) > 12:
                    raise ValueError("Nested powers exceed the symbolic calculation limit.")
            return value

        def convert(node):
            if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                if abs(node.value) > 1000000:
                    raise ValueError("Numeric constant exceeds limit.")
                return sp.Rational(str(node.value))
            if isinstance(node, ast.Name) and node.id in names:
                return names[node.id]
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = visit(node.operand)
                return -value if isinstance(node.op, ast.USub) else value
            if isinstance(node, ast.BinOp):
                left, right = visit(node.left), visit(node.right)
                if isinstance(node.op, ast.Add): return left + right
                if isinstance(node.op, ast.Sub): return left - right
                if isinstance(node.op, ast.Mult): return left * right
                if isinstance(node.op, ast.Div):
                    if right == 0: raise ValueError("Division by zero.")
                    if op == "solve" and right.free_symbols:
                        raise ValueError("Equation solving requires polynomial expressions.")
                    return left / right
                if isinstance(node.op, ast.Pow):
                    if not isinstance(right, sp.Integer) or abs(right) > 12:
                        raise ValueError("Powers require an integer exponent from -12 to 12.")
                    if op == "solve" and right < 0 and left.free_symbols:
                        raise ValueError("Equation solving requires polynomial expressions.")
                    return left ** right
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in functions and len(node.args) == 1 and not node.keywords and op != "solve":
                return functions[node.func.id](visit(node.args[0]))
            raise ValueError("Unsupported expression or function.")
        value = visit(tree.body)
        if value.has(sp.zoo, sp.nan, sp.oo, -sp.oo) or sp.count_ops(value) > 150:
            raise ValueError("Undefined or overly complex expression.")
        return value

    steps = []
    if op == "solve":
        if source.count("=") != 1:
            raise ValueError("Enter one equation, for example x^2 = 4.")
        left, right = map(parse, source.split("="))
        expr = left - right
        poly = sp.Poly(expr, var)
        if poly.degree() > 4 or expr.free_symbols - {var}:
            raise ValueError("Equation solving supports one-variable polynomials up to degree four.")
        if expr == 0:
            result = "All values satisfying the original expression's domain"
        elif poly.degree() == 0:
            result = "No solutions"
        else:
            roots = sp.solve(poly.as_expr(), var)
            roots = [root for root in roots if sp.simplify(expr.subs(var, root)) == 0]
            result = ", ".join(f"{var} = {root}" for root in roots) if roots else "No verified roots"
        steps = [f"Move both sides to one equation: {expr} = 0", "Solve the polynomial and substitute each returned root into the equation."]
    else:
        expr = parse(source)
        if op == "differentiate":
            value = sp.diff(expr, var)
            steps = [f"Differentiate {expr} with respect to {var}.", f"Exact derivative: {value}"]
        elif op == "integrate":
            value = sp.integrate(expr, var)
            if value.has(sp.Integral) or sp.simplify(sp.diff(value, var) - expr) != 0:
                raise ValueError("The engine could not verify a closed-form integral.")
            steps = [f"Find an antiderivative of {expr} with respect to {var}.", f"Differentiate {value} to check the result: {sp.diff(value, var)}."]
        else:
            value = {"simplify": sp.simplify, "factor": sp.factor, "expand": sp.expand,
                     "evaluate": lambda x: x}[op](expr)
            steps = [f"Input expression: {expr}", f"Exact {op} result: {value}"]
        if value.has(sp.zoo, sp.nan, sp.oo, -sp.oo):
            raise ValueError("The result is undefined.")
        result = str(value)
    if len(result) > 3000 or sum(map(len, steps)) > 6000:
        raise ValueError("Symbolic result exceeds the output limit.")
    return dict(ok=True, result=result, steps=steps, operation=op, variable=variable)


if __name__ == "__main__":
    try:
        print(json.dumps(compute(json.load(sys.stdin))))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:200] or "Unsupported symbolic expression."}))
