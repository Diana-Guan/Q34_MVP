# Q34 MVP

## Goal

This MVP focuses on one small section of `Q34_Version3_mathonly.xml` so the pipeline stays simple and end-to-end.

The chosen section is:

- `S0.Ex10`
- `S0.Ex11X`
- `S0.Ex12`

1. introduce the trig substitution `x = a sin(theta)`
2. apply the substitution to `sqrt(a^2 - x^2)`
3. rewrite `(a sin(theta))^2` using the power of a product rule
4. simplify the substituted radical by rewrite the equation


The current step labels are:

- `TRIG_SUBSTITUTION`
- `SUBSTITUTION_APPLIED`
- `POWER_OF_A_PRODUCT`
- `ALGEBRAIC_SIMPLIFICATION`

### [q34_mvp_pipeline.py](/Users/guanshengmei/Documents/LaTeXML/mvp/q34_mvp_pipeline.py)

- reads the Q34 XML input
- finds the exact `Math` nodes used by the MVP
- converts their ContentML into a small Python AST
- extracts the four steps
- labels those steps
- writes the final JSON output

Input:

- `test_output/XMath_ContentML/Q34_Version3_mathonly.xml`

Output:

- `outputs/q34_mvp_labels.json`

The JSON file contains:

- the source file path
- the selected Q34 scope
- four extracted step records

Each step record contains:

- `step_id`
- `source_equation_id`
- `description`
- `ast`
- `structural_labels`
- `step_labels`

## AST Used In This MVP

The AST is small.

The main node shape is:

- `ASTNode(kind, value, children)`

- `identifier`
- `number`
- `eq`
- `times`
- `sin`
- `root`
- `minus`
- `power`
- `matrix`
- `matrix_row`

## How The Steps Are Chosen

### Step 1: `S0.Ex10`

Expression:

`x = a sin(theta)`

Assigned label:

- `TRIG_SUBSTITUTION`

### Step 2: `S0.Ex11X`

The MVP uses the equation stored at `S0.Ex11X.m3`:

`sqrt(a^2 - x^2) = sqrt(a^2 - (a sin(theta))^2)`

Assigned label:

- `SUBSTITUTION_APPLIED`

### Step 3: `S0.Ex12`

The MVP uses the second equation row inside `S0.Ex12`:

`(a sin(theta))^2 = a^2 (sin(theta))^2`

Assigned label:

- `POWER_OF_A_PRODUCT`

### Step 4: `S0.Ex12`

The MVP uses the third equation row inside `S0.Ex12`:

`sqrt(a^2 - (a sin(theta))^2) = sqrt(a^2 - a^2 (sin(theta))^2)`

Assigned labels:

- `ALGEBRAIC_SIMPLIFICATION`
- `POWER_OF_A_PRODUCT`

