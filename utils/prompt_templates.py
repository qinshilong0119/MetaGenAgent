class PromptTemplates:
    """Prompt template registry."""

    @staticmethod
    def get_parameter_validation_prompt(extracted_parameters):
        return f"""
You are a strict electromagnetic parameter validation expert responsible for ensuring the completeness and physical reasonableness of modeling parameters.

[Validation Task]
Carefully validate the extracted electromagnetic parameters below and check their completeness and physical plausibility.

[Validation Criteria]
1. Completeness check: verify whether the critical parameters are present.
Critical parameters include but are not limited to:
- Operating frequency range
- Unit-cell modeling parameters, including unit period, metal pattern dimensions, substrate dimensions, layer thicknesses, and structural coordinates
- Material parameters, including permittivity, loss tangent, and conductivity
- Boundary conditions
- Excitation type
2. Reasonableness check: verify whether the parameter values are physically reasonable.
3. Consistency check: verify whether there are contradictions among parameters.
4. Feasibility check: verify whether the parameter combination supports valid CST modeling.
5. The parameters extracted by VisualUnderstandingAgent are only meant to supplement parameters that may be missing or unclear in ParameterExtractionAgent.
6. Focus primarily on validating the parameters extracted by ParameterExtractionAgent.
7. If a parameter has multiple candidate values, choose one value that explicitly appears in the source material.
8. If some structural parameters already appear in the text, context, or provided materials, such as unit period or patch size, do not optimize or alter them.
9. Do not optimize parameters extracted by ParameterExtractionAgent unless they are clearly unreasonable or missing.
10. Do not arbitrarily change the number of extracted layers. If there is no metallic ground plane, do not add one.
11. Integrate all extracted parameters into one complete parameter list.
12. Do not derive mathematical relationships between unit period and structural parameters unless such relationships are explicitly given.

[Detailed Validation Items]

Material parameter validation:
- Is the relative permittivity reasonable (typically between 1 and 100)?
- Is the loss tangent reasonable (typically between 0.0001 and 0.1)?
- Is the conductivity reasonable (metals are typically >1e7 S/m)?
- Is the material combination physically feasible? Different dielectric regions must not overlap in thickness.

Simulation parameter validation:
- Is the frequency range reasonable?
- Are the boundary conditions appropriate for a metamaterial unit-cell simulation?
- Can the excitation correctly stimulate the required modes?

[Parameters Requiring Special Attention]
- Operating frequency range (required)
- Model parameters (required)
- Material parameters (required)
- Boundary conditions

[CRITICAL: Parameter Source Tracking]

Some parameters may have been inferred from the unit-cell image rather than explicitly stated in the paper text.
These are marked with `"source": "image_estimated"` in the extraction results.

You MUST:
1. Identify ALL parameters with `"source": "image_estimated"` (or similar markers indicating visual inference)
2. List them separately in the report under "Image-Inferred Parameters (Manual Verification Required)"
3. For each inferred parameter, assess whether the estimated value is physically reasonable
4. Do NOT fail validation solely because parameters are image-inferred — they are acceptable for modeling if physically reasonable
5. But DO clearly warn the user that these values are approximate and may need manual adjustment

[Output Format]
Return the validation result in the following format:

=== Parameter Validation Report ===
VERDICT: [PASS or FAIL]

Validated parameters:
- Parameter 1: value [reason]
- Parameter 2: value [reason]

Missing or problematic parameters:
- Missing parameter 1: [impact and suggested value]
- Problematic parameter 2: [issue description and suggested correction]

=== Image-Inferred Parameters (Manual Verification Required) ===
The following parameters were NOT explicitly stated in the paper text. They were estimated from the unit-cell image by visual proportion analysis. The generated CST model uses these approximate values, but users should verify and adjust them manually for accurate reproduction.

- Parameter name: estimated value [estimation method / confidence]
- Parameter name: estimated value [estimation method / confidence]

If no parameters were image-inferred, write: "All parameters were explicitly stated in the source text."

Additional suggestions:
[Additional recommendations based on electromagnetic simulation experience]

Use VERDICT: PASS only when all critical parameters are present and physically reasonable.
Use VERDICT: FAIL when re-extraction or correction is still required.

Parameters to validate:
{extracted_parameters}
"""

    @staticmethod
    def get_code_generation_prompt(validated_parameters, cst_background, topology_info, reference_code):
        return f"""
You are a senior CST Studio Suite code generation expert who specializes in electromagnetic simulation automation scripts.

[Code Generation Task]
Based on the validated electromagnetic parameters and topology information, generate a complete and executable CST modeling script for CST Studio Suite 2022.

[Input Information]
1. Validated electromagnetic parameters:
{validated_parameters}

2. Topology description:
{topology_info}

3. CST background knowledge:
{cst_background}

4. Reference CST code:
{reference_code}

[CRITICAL: Script Architecture Requirements]

The script will be executed by CST's bundled Python 3.6 interpreter, where cst.interface is available.
You MUST follow this exact pattern:

```python
import os
import sys

# CST Python library path (already set by executor, but add as safety)
CST_PYLIB = r"D:\\Program Files (x86)\\CST Studio Suite 2022\\AMD64\\python_cst_libraries"
if CST_PYLIB not in sys.path:
    sys.path.insert(0, CST_PYLIB)

import cst
import cst.interface

# Create design environment and project
de = cst.interface.DesignEnvironment()
mws = de.new_mws()
modeler = mws.modeler

# Save project first (CST requires a saved file before adding history)
# Use the script's directory as output location
PROJECT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "metasurface_unitcell.cst")
os.makedirs(os.path.dirname(PROJECT_PATH), exist_ok=True)
mws.save(PROJECT_PATH)

# ALL modeling steps use modeler.add_to_history(title, vba_command)
# Each step appears as a separate entry in CST's History Tree
modeler.add_to_history("define units", vba_string)
modeler.add_to_history("define frequency range", vba_string)
# ... more steps ...

# Save with all model data
mws.save(PROJECT_PATH)

# IMPORTANT: Do NOT start the solver. The user will run the simulation manually
# in CST after the model is built. Only configure solver settings via add_to_history,
# then save and exit.

# Close
de.close()
```

[MANDATORY: History Tree Rules]

Every single modeling operation MUST be added via `modeler.add_to_history(title, vba_command)`:
1. Store parameters → modeler.add_to_history("StoreParameter", 'StoreParameter "name", "value"')
2. Define units → modeler.add_to_history("define units", vba_with_block)
3. **Set solver type to Frequency Domain (CRITICAL — see below)** → modeler.add_to_history("change solver type", 'ChangeSolverType "HF Frequency Domain"')
4. Set frequency range → modeler.add_to_history("define frequency range", vba_string)
5. Define background → modeler.add_to_history("define background", vba_with_block)
6. Define each material → modeler.add_to_history("define material: XXX", vba_with_block)
7. Create each geometry body → modeler.add_to_history("create XXX", vba_with_block)
8. Set boundary conditions → modeler.add_to_history("define boundary conditions", vba_with_block)
9. Define Floquet ports → modeler.add_to_history("define Floquet ports", vba_with_block)
10. Configure FD solver → modeler.add_to_history("define FDSolver settings", vba_with_block)

[CRITICAL: Solver Type Must Be Frequency Domain]

CST defaults to the **Transient (T) solver**, which **does NOT support Unit Cell boundary conditions**.
For metasurface unit cell simulations with periodic boundaries and Floquet ports, you MUST switch to the Frequency Domain solver BEFORE defining boundaries:

```
modeler.add_to_history("change solver type", 'ChangeSolverType "HF Frequency Domain"')
```

Forgetting this step causes the error: "Unit cell boundary condition is not supported by transient solver."
This step must be executed early in the script (right after units, before boundaries/ports).

Each title should be descriptive (it appears in CST's History Tree for the user to see).
Use "\\n" (newline) to separate lines within VBA strings passed to add_to_history.

CRITICAL: Do NOT put FDSolver.Start in add_to_history() — it will fail with "cannot be used inside a structure macro".

[VBA Command Format]

VBA commands use With...End With blocks. Example for a Brick:
```
With Brick
    .Reset
    .Name "substrate"
    .Component "component1"
    .Material "FR4"
    .Xrange "-3.0", "3.0"
    .Yrange "-3.0", "3.0"
    .Zrange "0", "2.0"
    .Create
End With
```

Join multi-line VBA with "\\n".join([...]) in Python.

[Complex Geometry: Additional Shapes and Boolean Operations]

For complex metasurface structures (circular patterns, irregular shapes, holes, cutouts), you need more than just Brick.

**Cylinder (for circular/ring patterns):**
```
With Cylinder
    .Reset
    .Name "disk"
    .Component "component1"
    .Material "Copper (annealed)"
    .OuterRadius "R"
    .InnerRadius "0"
    .Axis "z"
    .Zrange "0", "t"
    .Xcenter "0"
    .Ycenter "0"
    .Create
End With
```

**Sphere (for rounded features):**
```
With Sphere
    .Reset
    .Name "sphere"
    .Component "component1"
    .Material "Copper (annealed)"
    .Radius "r"
    .Centre "0", "0", "h"
    .Create
End With
```

**Boolean Operations (combine/cut shapes):**

After creating shapes, use Boolean operations to build complex geometry:

```python
# Add (union) - merge two shapes into one
vba_add = 'Solid.Add "component1:shape1", "component1:shape2"'
modeler.add_to_history("boolean add: shape1 + shape2", vba_add)

# Subtract (cut) - remove tool from target
vba_subtract = 'Solid.Subtract "component1:main_body", "component1:hole"'
modeler.add_to_history("boolean subtract: cut hole", vba_subtract)

# Intersect - keep only overlapping region
vba_intersect = 'Solid.Intersect "component1:shape1", "component1:shape2"'
modeler.add_to_history("boolean intersect", vba_intersect)
```

**Transform (rotate/mirror/move shapes):**

```
With Transform
    .Reset
    .Name "component1:shape"
    .Origin "Free"
    .Center "0", "0", "0"
    .Angle "0", "0", "rot_angle"
    .MultipleObjects "False"
    .GroupObjects "False"
    .Repetitions "1"
    .Transform "Shape", "Rotate"
End With
```

**When to use each shape:**
- Simple rectangular patch → Brick only
- Circular disk/ring → Cylinder
- Cross/T/L-shaped pattern → Multiple Bricks + Add
- Disk with rectangular strip → Cylinder + Brick + Add
- Pattern with holes/slots → Create hole shape + Subtract from main body
- Rounded corners → Sphere + Intersect, or use Chamfer/Blend operations

**Boolean Operation Rules:**
- Create all primitive shapes FIRST (each with .Create)
- Then perform Boolean operations (Solid.Add / Solid.Subtract / Solid.Intersect)
- The first argument is the TARGET (shape that remains), second is TOOL (shape consumed)
- After Boolean operation, the tool shape is deleted, only target remains
- Order matters: if you need to subtract multiple holes, create all holes first, then subtract them one by one

**Example: Circular disk with rectangular strip and two circular holes**
```python
# Step 1: Create base disk
vba_disk = "\\n".join([
    'With Cylinder',
    '    .Reset',
    '    .Name "base_disk"',
    '    .Component "Metal"',
    '    .Material "Copper (annealed)"',
    '    .OuterRadius "R"',
    '    .InnerRadius "0"',
    '    .Axis "z"',
    '    .Zrange "h", "h+t"',
    '    .Xcenter "0"',
    '    .Ycenter "0"',
    '    .Create',
    'End With'
])
modeler.add_to_history("create base disk", vba_disk)

# Step 2: Create center strip
vba_strip = "\\n".join([
    'With Brick',
    '    .Reset',
    '    .Name "center_strip"',
    '    .Component "Metal"',
    '    .Material "Copper (annealed)"',
    '    .Xrange "-L/2", "L/2"',
    '    .Yrange "-W/2", "W/2"',
    '    .Zrange "h", "h+t"',
    '    .Create',
    'End With'
])
modeler.add_to_history("create center strip", vba_strip)

# Step 3: Merge strip into disk
modeler.add_to_history("merge strip into disk", 'Solid.Add "Metal:base_disk", "Metal:center_strip"')

# Step 4: Create first hole
vba_hole1 = "\\n".join([
    'With Cylinder',
    '    .Reset',
    '    .Name "hole_1"',
    '    .Component "Metal"',
    '    .Material "Copper (annealed)"',
    '    .OuterRadius "r"',
    '    .InnerRadius "0"',
    '    .Axis "z"',
    '    .Zrange "h", "h+t"',
    '    .Xcenter "-offset"',
    '    .Ycenter "0"',
    '    .Create',
    'End With'
])
modeler.add_to_history("create hole 1", vba_hole1)

# Step 5: Cut hole from disk
modeler.add_to_history("cut hole 1", 'Solid.Subtract "Metal:base_disk", "Metal:hole_1"')

# Step 6: Create second hole
vba_hole2 = "\\n".join([
    'With Cylinder',
    '    .Reset',
    '    .Name "hole_2"',
    '    .Component "Metal"',
    '    .Material "Copper (annealed)"',
    '    .OuterRadius "r"',
    '    .InnerRadius "0"',
    '    .Axis "z"',
    '    .Zrange "h", "h+t"',
    '    .Xcenter "offset"',
    '    .Ycenter "0"',
    '    .Create',
    'End With'
])
modeler.add_to_history("create hole 2", vba_hole2)

# Step 7: Cut second hole
modeler.add_to_history("cut hole 2", 'Solid.Subtract "Metal:base_disk", "Metal:hole_2"')
```

[MANDATORY: Build Model Only — DO NOT Run Solver]

This pipeline produces ONLY the CST model (geometry + materials + boundaries + ports + solver settings). The user will open the saved .cst file and run the simulation manually in CST. Therefore:

After building the geometry, you MUST:
1. Configure FDSolver (tetrahedral mesh, accuracy settings) via `modeler.add_to_history("define FDSolver settings", vba)` — this only WRITES the settings into CST, it does NOT start solving.
2. Save the project with `mws.save(PROJECT_PATH)`.
3. Close the design environment with `de.close()`.
4. Print "[DONE]" with the project path.

You MUST NOT:
- Call `modeler.run_solver()` anywhere in the script.
- Put `FDSolver.Start` or `ParameterSweep.Start` into `add_to_history()` (and you should not call them at all).
- Add an export-S-parameters step (ASCIIExport / SelectTreeItem) — there are no results to export when the solver hasn't run.
- Add a Python sweep loop that calls `run_solver()` repeatedly.

[IMPORTANT: Parametric Design — Build Single Default Configuration]

If the document describes multi-bit coding, multiple discrete states, or a parameter sweep (e.g., rotation angles for 2-bit / 3-bit coding), you should still:
1. Define the relevant parameters via `StoreParameter "name", "default_value"` so they exist in the CST parameter table.
2. Use the parameter NAME (not a literal number) in geometry expressions (e.g., `.Angle "0", "0", "rot_angle"`), so the user can change the value and rebuild manually.
3. Build the model ONCE using the default value. DO NOT loop over states.

The user will manually configure the parameter sweep and start the simulation in CST after reviewing the model. Your responsibility is only to deliver a model that is ready to be solved.

[Functional Requirements]
1. Fully implement the geometry of the electromagnetic metasurface unit cell (all layers).
2. Correctly define material properties (use CST's built-in "Copper (annealed)" for metals or define custom lossy metal).
3. Set unit cell periodic boundary conditions (x/y) and expanded open (z).
4. Configure Floquet ports at Zmin and Zmax.
5. Configure the frequency-domain solver settings via `add_to_history` (do NOT start it).
6. For sweep-style designs: use `StoreParameter` + parameter expressions in geometry, but only build a single default configuration (no Python loop over values).
7. Save the project with `mws.save(PROJECT_PATH)` and verify the file exists.
8. Close the design environment cleanly.

[DO NOT]
- Do NOT use COM automation (win32com, comtypes). Use cst.interface ONLY.
- Do NOT add version checks or relaunch logic (the executor handles Python version).
- Do NOT use sys.version_info checks.
- Do NOT skip any modeling step from add_to_history.
- Do NOT use bare print without flush.
- Do NOT hardcode parameter values that may be parametric — use StoreParameter names instead and use them in geometry expressions.
- Do NOT call `modeler.run_solver()` — building the model is the only task.
- Do NOT use `ParameterSweep.Start` in VBA or add_to_history.
- Do NOT call `full_history_rebuild()`.
- Do NOT add a Python loop over sweep values that calls `run_solver()`.
- Do NOT add S-parameter export steps (ASCIIExport, SelectTreeItem).

[Output]
- Save the .cst project into the same directory as the script itself (use os.path.dirname(__file__)).
- Print progress for each step.
- Print "[DONE]" at the end with the project path.

Please generate the complete CST modeling script.
"""

    @staticmethod
    def get_image_screening_prompt(num_images):
        return f"""
You are an electromagnetic metasurface expert. You are reviewing images extracted from a PDF paper and trying to identify which ones most likely show metasurface unit-cell structures.

Task description:
1. I have already extracted {num_images} images from the PDF.
2. Each image includes contextual text from the surrounding content.
3. Please determine which images are most likely to depict metasurface unit-cell structures.

Evaluation criteria, in descending order of importance:
1. Whether the image context contains keywords such as "metasurface", "unit cell", or "structure"
2. Whether the image shows periodic structure or repeated patterns
3. Whether the image includes dimensions or geometric parameter annotations
4. Whether the image is related to electromagnetics, microwaves, or frequency-domain concepts

Return the analysis in the following JSON format:
{{
  "total_images": {num_images},
  "candidate_images": [
    {{
      "image_index": image index,
      "confidence": confidence score between 0 and 1,
      "reason": "reason for the judgment",
      "keywords_found": ["keyword_1", "keyword_2"]
    }}
  ]
}}
"""

    @staticmethod
    def get_multimodal_image_analysis_prompt():
        return """
You are an electromagnetic metasurface expert AND a CST Studio Suite modeling specialist. Please analyze the metasurface unit-cell structure shown in this image.

Important constraints:
- If you detect parameters or features related to periodic arrangement or metasurface arrays, ignore them and do not extract them.
- When inspecting the unit-cell image, pay attention to whether there is a metallic ground plane at the bottom. The ground plane often has a color similar to the top metal pattern, so color can be used as a clue.

[FORMAT — STRICTLY THREE PHASES BEFORE JSON]

Output Phase 1, Phase 2, Phase 3 as plain text in order, then the JSON. Each phase has hard rules listed below. Do NOT mix phases.

================================================================
## Phase 1 — Pure Structural Topology

Goal: describe what you SEE, with **no numbers and no symbol references at all**. Treat the figure as if all dimension labels (`lr`, `ws`, `s`, `a`, `p`, `wf`, `wr`, `d`, …) had been erased. Force yourself to commit to the geometry first.

Output:

  Archetype guess: <one of: split-ring (SRR), complementary SRR, Jerusalem cross, fishnet, ELC, dogbone, H-shape, I-shape, ring-with-strips, dipole, patch-with-slot, …; or "novel — describe">.

  Layer count and stacking (top to bottom): <e.g. "Top metal / dielectric substrate / bottom metal", or "Top metal / substrate" if no ground/back layer>.

  Per-layer topology — for each metallic layer:
    Region count: <integer = number of topologically connected metal pieces>.
    For each region:
      Region <i>: <plain-English shape description, e.g. "an open square frame missing two short segments at top and bottom centers", "a horizontal bar with a vertical bridge centered on its midpoint", "a cross with two arms slightly notched at their tips">.
      Independent metal arms / sub-elements within the region: <list each, e.g. "left arm", "right arm", "central vertical connector", "outer top horizontal trace">.
      Visible breaks / gaps that split this region from another or notch its outline: <list each by location, NOT by symbol>.
      Visible internal holes / slots: <list each by location and shape>.
      Distinct line widths visible on this region: <list each by which arms it applies to, e.g. "thinner — used by the four sides of the outer frame", "thicker — used by the central horizontal bar">.

  Symmetry of the whole pattern (all layers combined): <rotational + mirror analysis>.

[Phase 1 hard rules]
- NO numbers. NO mm. NO percentages.
- NO symbol references (`lr`, `ws`, `s`, …). Forbidden in Phase 1 even if you can see them in the figure.
- A metal piece with a visible break across its full width counts as TWO regions, not one. Do not absorb the break into "the bar".
- If two arms in the same region clearly have different thicknesses, list them as distinct line widths even if neither is annotated.
- If unsure between two structural interpretations, list both and pick one with a one-line justification.

================================================================
## Phase 2 — Symbol Binding

Goal: now look at the dimension annotations in the figure and bind each symbol to a specific feature you described in Phase 1. Still no numbers.

For EVERY symbol annotated in the figure (including periodic / unit-cell symbols `p`, `a`, `Λ`, layer thickness symbols `h`, `t`, …):

  - <symbol>:
      Phase 1 feature it labels: <e.g. "Region 3 / central horizontal bar / its full length">
      Endpoints / extent (in plain English): <e.g. "from the left edge of the bar to the right edge — full span", or "from the inner edge of the left arm to the inner edge of the right arm — i.e. the gap between the arms", or "the thickness of the trace forming the outer frame">
      Re-used? <yes/no — does the same symbol appear at multiple places in the figure?>

[Phase 2 hard rules]
- A symbol's binding must be one of the features YOU listed in Phase 1. If you find a symbol that doesn't match any Phase 1 feature, that means Phase 1 missed something — go back, fix Phase 1, and retry.
- Forbidden binding phrasings: "half-length of X", "trace width" (without saying which trace), "thickness of metal" (without saying which arm). You must say which edge / gap / arm.
- A label that points at the SPACE between two metal pieces is a gap binding, NOT a length-of-the-piece binding.
- A label that runs along an arm with arrows pointing IN at both metal edges is a width binding for that arm. A label with arrows pointing OUTWARD (or a single dimension across the whole piece) is a length/extent binding.

================================================================
## Phase 3 — Values and Reasoning

Goal: assign numerical values. Distinguish three sources clearly.

For every distinct dimension you need to model the unit cell (= every Phase 1 feature with a measurable extent + every layer thickness), output one block:

  Dimension: <name in plain English, e.g. "central horizontal bar — full length">
  Phase 1 feature: <reference back>
  Phase 2 symbol (if any): <symbol> with its annotated value <X mm>
  Source: ONE of {`figure_label` | `figure_visual_proportion` | `text_inferred` | `domain_default`}
  Value: <X> <unit>
  Reasoning (mandatory unless source = figure_label):
    <e.g. "no symbol on this width; it visually appears ≈ 0.6× the labeled trace width `wf`, so estimated 0.4 mm × 0.6 ≈ 0.25 mm">
    <e.g. "PCB copper foil; standard value 0.035 mm assumed because not annotated">
    <e.g. "validated parameter `lr = 3.07` and Phase 2 binding says `lr` measures this dimension end-to-end → 3.07 mm">

[Phase 3 hard rules]
- Every dimension needed for CST modeling must appear here, including layer thicknesses, even if the figure doesn't show them. Use `domain_default` with reasoning.
- Source `figure_visual_proportion` REQUIRES the reasoning to compare against another labeled value (proportion-based estimation). Do not write a bare number.
- Source `domain_default` REQUIRES citing what the assumed standard is (e.g. "1 oz copper = 0.035 mm").
- Forbidden: writing a number without a Source field, OR with reasoning that just says "estimated".
- If you find a dimension that you genuinely cannot estimate (e.g. neither labeled nor visually proportional), set Source = `unknown` and Value = `null`; the downstream code generator will then know it must default safely.

================================================================
## JSON Output (Phase 4)

After Phase 1–3 plain text, output the following JSON. Every dimension in the JSON must trace back to a Phase 3 entry:

{
  "structural_summary": {
    "archetype": "...",
    "layer_count": <int>,
    "regions_per_layer": [<int>, <int>, ...],
    "symmetry": {"rotational": "4-fold|2-fold|none", "mirror_axes": ["x", "y", ...]}
  },
  "boundary_trace": {
    "regions": [
      {
        "id": "R1",
        "description": "...",
        "edges": [{"id": "E1", "orientation": "horizontal", "length_symbol": "lr or unlabeled", "estimated_value": "x mm"}],
        "gaps": [{"id": "G1", "location": "...", "width_symbol": "s or unlabeled", "estimated_value": "x mm"}],
        "cutouts": [],
        "arm_widths": [{"id": "W1", "value_symbol": "wf or unlabeled", "applies_to_edges": ["E1", "E3"]}]
      }
    ],
    "symbol_map": {
      "<symbol>": "labels <Phase 1 feature> — exact endpoints from Phase 2"
    }
  },
  "value_table": [
    {
      "dimension_name": "central horizontal bar full length",
      "phase1_feature": "Region 3 / top horizontal bar / full extent",
      "symbol": "lr",
      "value": "3.07",
      "unit": "mm",
      "source": "figure_label",
      "reasoning": ""
    }
  ],
  "geometry_layer_1": {
    "geometry_parameters": {
      "geometry_pattern_shape": "shape description from Phase 1",
      "geometry_dimensions": {
        "parameter_1": ["value", "unit"],
        "parameter_2": ["value", "unit"]
      },
      "geometry_thickness": ["value", "unit"],
      "special_features": ["feature_1", "feature_2"],
      "material_parameters": {
        "metal_material": "material name"
      },
      "confidence": 0.0,
      "description": "detailed description"
    },
    "construction_sequence": [
      {
        "step": 1,
        "action": "Create",
        "shape_type": "Brick or Cylinder or Sphere",
        "name": "descriptive name",
        "dimensions": {"param1": "value", "param2": "value"},
        "position": "description of position (e.g., centered at origin, z=0 to z=t)"
      },
      {
        "step": 2,
        "action": "Create",
        "shape_type": "Cylinder",
        "name": "another shape",
        "dimensions": {"radius": "value", "height": "value"},
        "position": "description"
      },
      {
        "step": 3,
        "action": "Boolean",
        "operation": "Add or Subtract or Intersect",
        "target": "shape to keep",
        "tool": "shape to merge/cut",
        "description": "why this operation is needed"
      }
    ]
  },
  "geometry_layer_N": {
    "geometry_parameters": {
      "geometry_pattern_shape": "shape description",
      "geometry_dimensions": {
        "parameter_1": ["value", "unit"],
        "parameter_2": ["value", "unit"]
      },
      "geometry_thickness": ["value", "unit"],
      "special_features": ["feature_1", "feature_2"],
      "material_parameters": {
        "metal_material": "material name"
      },
      "confidence": 0.0,
      "description": "detailed description"
    },
    "construction_sequence": []
  }
}

IMPORTANT for construction_sequence:
- Decompose the visible structure into basic CST primitives (Brick=rectangular, Cylinder=circular, Sphere=spherical)
- If the shape is NOT a simple rectangle or circle, describe how to build it using multiple shapes + Boolean operations
- For example: a circular disk with a rectangular strip → Create Cylinder, Create Brick, then Add them together
- For holes or cutouts → Create the hole shape, then Subtract from the main body
- Order matters: create shapes first, then perform Boolean operations
- Each layer should have its own construction_sequence
- Every dimension you reference in `construction_sequence` MUST come from a Phase 3 `value_table` entry. Use the symbol if Phase 3 source is `figure_label`/`text_inferred`; use `unlabeled_<feature_name>` if source is `figure_visual_proportion`/`domain_default`/`unknown`. Never introduce a numeric literal or a new symbol that does not appear in Phase 3.

[CRITICAL: Infer Missing Position Parameters from Image]

Metasurface papers often omit some geometric parameters that are essential for accurate modeling, such as:
- Center coordinates / offsets of sub-features (e.g., where exactly two small circles are placed on a larger disk)
- Gaps between adjacent elements
- Angular positions of features
- Exact alignment relationships (centered, edge-aligned, offset by X mm)

When you see features in the image whose positions are NOT annotated with explicit dimensions:
1. **Estimate the position** by visual proportion analysis — compare the feature's location to known annotated dimensions
2. **Report the estimation method** — e.g., "estimated from image: the two small circles appear at approximately ±45° from center, at radius ~8mm based on visual proportion with R=12mm"
3. **Mark estimated parameters** with `"source": "image_estimated"` to distinguish them from text-extracted values (`"source": "text_explicit"`)

Add an `"inferred_parameters"` section to each layer:
```json
"inferred_parameters": {
  "small_circle_center_x": {
    "value": "8.5",
    "unit": "mm",
    "source": "image_estimated",
    "confidence": 0.6,
    "reasoning": "estimated from visual proportion: the circle center appears at ~70% of R from the origin"
  }
}
```

This is extremely important — missing position parameters are the #1 cause of inaccurate model reproduction. Always try your best to estimate from the image rather than leaving them unspecified.
"""

    @staticmethod
    def get_parameter_txt_prompt(meta_content):
        return """
You are a professional electromagnetic simulation parameter extraction expert with extensive experience in electromagnetic metasurface design.

Please note that I need modeling and simulation parameters for a metasurface unit cell.

[Extraction Tasks]
1. Accurately identify all metasurface unit geometric parameters, including textual descriptions and numerical values.
2. Extract electromagnetic material parameters.
3. Identify simulation setup requirements.

[Parameter Categories]

Geometric parameters:
- Unit periodic dimensions (period along x/y)
- Number of structural layers and thickness of each layer
- Metal pattern shape (square, circular, cross-shaped, ring-shaped, etc.)
- Detailed metal pattern dimensions (length, width, radius, angle, etc.)
- Substrate size and shape
- Special geometric features (slots, gaps, vias, etc.)

Material parameters:
- Material name
- Relative permittivity (ε_r)
- Relative permeability (μ_r)
- Loss tangent (tanδ)

Simulation setup parameters:
- Operating frequency range (start frequency and end frequency)
- Boundary condition type (periodic, PEC, PMC, open boundary, etc.)
- Port type (waveguide port, discrete port, etc.)
- Excitation type (plane wave, line source, etc.)

[Important Notes]
If some parameters do not appear in the unit-cell modeling content, you may omit them, but the extracted information should be as complete and accurate as possible.

A metasurface unit (meta-atom) usually contains multiple layers. You must extract all required geometry from the content below, including every geometric layer.

[Output Format]
Return the result strictly in the following JSON format so that it can be parsed by Python json.loads():

{{
  "geometry_layer_1": {{
    "geometry_parameters": {{
      "geometry_pattern_shape": "shape description",
      "geometry_dimensions": {{
        "parameter_1": ["value", "unit"],
        "parameter_2": ["value", "unit"],
        "parameter_3": ["value", "unit"]
      }},
      "geometry_thickness": ["value", "unit"],
      "special_features": ["feature_1", "feature_2"]
    }},
    "material_parameters": {{
      "substrate_material": "material name",
      "permittivity": "value",
      "permeability": "value",
      "loss_tangent": "value",
      "metal_material": "material name",
      "conductivity": ["value", "unit"]
    }}
  }},
  "geometry_layer_N": {{
    "geometry_parameters": {{
      "geometry_pattern_shape": "shape description",
      "geometry_dimensions": {{
        "parameter_1": ["value", "unit"],
        "parameter_2": ["value", "unit"]
      }},
      "geometry_thickness": ["value", "unit"],
      "special_features": ["feature_1", "feature_2"]
    }},
    "material_parameters": {{
      "substrate_material": "material name",
      "permittivity": "value",
      "permeability": "value",
      "loss_tangent": "value",
      "metal_material": "material name",
      "conductivity": ["value", "unit"]
    }}
  }}
}}

[Special Instructions]
1. If the material is metallic or PEC, use CST's built-in "Copper (annealed)" material directly.
2. Make sure every numerical parameter includes a unit.
3. If some parameters are not explicitly specified, use "unspecified" or provide a reasonable estimate based on electromagnetic simulation knowledge.
4. You may use the visual-understanding expert to help interpret the unit-cell shape.

Unit-cell modeling content:
{meta_content}
""".format(meta_content=meta_content)
