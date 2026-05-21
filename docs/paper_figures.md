# Paper Figures - Mermaid Diagrams

These diagrams can be rendered at https://mermaid.live or any Mermaid-compatible tool.
Export as SVG/PNG for paper use.

---

## Figure 1: System Architecture (Overall Block Diagram)

```mermaid
graph TB
    subgraph Input
        PDF["Academic Paper (PDF)"]
    end

    subgraph Orchestrator["Orchestrator (GPT) - Plan-Execute-Reflect Loop"]
        direction TB
        PLAN["Plan<br/>(Assess document, set strategy)"]
        EXEC["Execute<br/>(Call selected tool)"]
        REFLECT["Reflect<br/>(Evaluate progress, adjust)"]
        FINISH["Finish<br/>(Generate report)"]
    end

    subgraph Phase1["Phase 1: Information Acquisition"]
        T1["load_documents<br/>(PyMuPDF)"]
        T2["extract_images<br/>(Region rendering + Gemini scoring)"]
    end

    subgraph Phase2["Phase 2: Multi-modal Parameter Extraction"]
        T3["extract_text_parameters<br/>(GPT)"]
        T4["extract_visual_parameters<br/>(Gemini)"]
    end

    subgraph Phase3["Phase 3: Validation & Analysis"]
        T5["validate_parameters<br/>(GPT)"]
        T6["re_extract_parameters<br/>(GPT)"]
        T7["analyze_topology<br/>(GPT)"]
    end

    subgraph Phase4["Phase 4: Code Generation & Execution"]
        T8["generate_cst_code<br/>(Claude)"]
        T9["run_cst_code<br/>(CST Python 3.6)"]
        T10["fix_cst_code<br/>(Claude)"]
    end

    subgraph Output
        CST[".cst Project File"]
        SPARAM["S-Parameter Results"]
        REPORT["Execution Report"]
    end

    PDF --> Orchestrator
    Orchestrator --> Phase1
    Orchestrator --> Phase2
    Orchestrator --> Phase3
    Orchestrator --> Phase4
    Phase4 --> Output

    T5 -->|FAIL| T6
    T6 -->|retry| T5
    T9 -->|ERROR| T10
    T10 -->|retry| T9
```

---

## Figure 2: Plan-Execute-Reflect Decision Loop (Core Innovation)

```mermaid
flowchart TD
    START["Start: User Goal + System Prompt"] --> PLAN

    PLAN["action: plan<br/>- Assess document type/complexity<br/>- Determine structure type<br/>- Plan execution steps<br/>- Decide which tools to skip"]
    
    PLAN --> DECISION{"LLM Decision"}
    
    DECISION -->|"action: execute"| EXECUTE["Execute Tool<br/>- Select tool based on reasoning<br/>- Pass arguments<br/>- Receive AgentMessage result"]
    DECISION -->|"action: reflect"| REFLECT["Reflect<br/>- Evaluate completeness<br/>- Assess confidence<br/>- Check strategy effectiveness<br/>- Identify issues<br/>- Adjust plan if needed"]
    DECISION -->|"action: finish"| FINISH["Finish<br/>- Save reasoning trace<br/>- Generate final report"]
    
    EXECUTE --> UPDATE["Update State<br/>+ Log reasoning"]
    UPDATE --> NUDGE{"Reflection<br/>nudge?"}
    NUDGE -->|"After load_documents<br/>After validate<br/>After code failure"| PROMPT_REFLECT["Inject reflection prompt"]
    NUDGE -->|"No"| DECISION
    PROMPT_REFLECT --> DECISION
    
    REFLECT --> DECISION
    
    FINISH --> END["Output: .cst + Report + Reasoning Trace"]

    style PLAN fill:#e1f5fe
    style REFLECT fill:#fff3e0
    style EXECUTE fill:#e8f5e9
    style FINISH fill:#fce4ec
```

---

## Figure 3: Detailed Pipeline Flow (All Tools & Data Flow)

```mermaid
flowchart TD
    %% Input
    PDF["Input: Metasurface Paper (PDF)"]
    
    %% Phase 1
    PDF --> LOAD["load_documents<br/>(PyMuPDF full text extraction)"]
    LOAD --> DOC_TEXT["Document Text<br/>+ CST Reference Materials"]
    PDF --> EXTRACT_IMG["extract_images<br/>(Page region rendering)"]
    EXTRACT_IMG --> FILTER["Filter: size > 150x150<br/>Merge adjacent sub-figures"]
    FILTER --> SCORE["Gemini Visual Scoring (0-10)"]
    SCORE --> BEST_IMG["Best Structure Image"]
    
    %% Phase 2
    DOC_TEXT --> TEXT_EXTRACT["extract_text_parameters (GPT)<br/>Geometry + Material + Simulation"]
    TEXT_EXTRACT --> TEXT_PARAMS["Text Parameters (JSON)"]
    
    BEST_IMG --> VISUAL_EXTRACT["extract_visual_parameters (Gemini)<br/>+ Construction sequence<br/>+ Missing param inference"]
    DOC_TEXT -.->|context| VISUAL_EXTRACT
    VISUAL_EXTRACT --> VISUAL_PARAMS["Visual Parameters<br/>(with source tracking)"]
    
    %% Phase 3
    TEXT_PARAMS --> MERGE["Merge Parameters"]
    VISUAL_PARAMS --> MERGE
    MERGE --> VALIDATE["validate_parameters (GPT)<br/>Completeness + Physics + Consistency"]
    
    VALIDATE -->|"PASS"| TOPOLOGY["analyze_topology (GPT)<br/>Layer stack + Construction steps<br/>+ Boolean operations"]
    VALIDATE -->|"FAIL + feedback"| RE_EXTRACT["re_extract_parameters (GPT)<br/>(Feedback-guided)"]
    RE_EXTRACT -->|"max 3 rounds"| VALIDATE
    
    %% Phase 4
    TOPOLOGY --> CODEGEN["generate_cst_code (Claude)<br/>Full CST Python script"]
    CODEGEN --> SCRIPT["CST Python Script<br/>(add_to_history + run_solver)"]
    SCRIPT --> RUN["run_cst_code<br/>(CST Python 3.6 subprocess)"]
    
    RUN -->|"SUCCESS"| OUTPUT["Output:<br/>.cst project<br/>S-parameters<br/>Report"]
    RUN -->|"ERROR + stderr"| FIX["fix_cst_code (Claude)<br/>Error analysis + repair"]
    FIX -->|"max 3 rounds"| RUN

    %% Styling
    style PDF fill:#ffebee
    style OUTPUT fill:#e8f5e9
    style VALIDATE fill:#fff3e0
    style RUN fill:#e3f2fd
```

---

## Figure 4: Multi-Model Routing Strategy

```mermaid
graph LR
    subgraph Tasks["Sub-Tasks"]
        ORCH["Orchestration & Decision"]
        TEXT["Text Extraction"]
        VIS["Visual Analysis"]
        VAL["Validation"]
        TOPO["Topology Analysis"]
        CODE["Code Generation"]
        FIX["Code Repair"]
    end

    subgraph Models["LLM Models"]
        GPT["GPT<br/>(Instruction following<br/>JSON stability<br/>Long context)"]
        GEMINI["Gemini<br/>(Native multimodal<br/>Visual reasoning<br/>Image understanding)"]
        CLAUDE["Claude<br/>(Code generation<br/>Long output<br/>API knowledge)"]
    end

    ORCH --> GPT
    TEXT --> GPT
    VAL --> GPT
    TOPO --> GPT
    VIS --> GEMINI
    CODE --> CLAUDE
    FIX --> CLAUDE

    style GPT fill:#e3f2fd
    style GEMINI fill:#fff3e0
    style CLAUDE fill:#fce4ec
```

---

## Figure 5: Feedback Loop Detail

```mermaid
flowchart LR
    subgraph Loop1["Feedback Loop 1: Parameter Validation"]
        direction TB
        EXT1["extract_parameters"] --> VAL1["validate_parameters"]
        VAL1 -->|"PASS<br/>confidence > 0.8"| NEXT1["Continue to<br/>topology analysis"]
        VAL1 -->|"FAIL<br/>+ specific feedback:<br/>'missing substrate thickness'<br/>'epsilon out of range'"| RE1["re_extract_parameters"]
        RE1 -->|"Enhanced prompt<br/>with feedback"| VAL1
    end

    subgraph Loop2["Feedback Loop 2: Code Execution"]
        direction TB
        GEN2["generate_cst_code"] --> RUN2["run_cst_code"]
        RUN2 -->|"SUCCESS<br/>returncode=0"| NEXT2["FINISH"]
        RUN2 -->|"ERROR<br/>+ full stderr"| REFLECT2["Orchestrator Reflects:<br/>Syntax error? -> fix<br/>Architecture error? -> regenerate"]
        REFLECT2 -->|"fix"| FIX2["fix_cst_code"]
        REFLECT2 -->|"regenerate"| GEN2
        FIX2 --> RUN2
    end
```

---

## Figure 6: CST Code Execution Environment

```mermaid
flowchart TD
    subgraph SystemPython["System Python 3.10+ (MetaGenAgent Runtime)"]
        AGENT["MetaGenAgent Orchestrator"]
        SCRIPT["Generated Script:<br/>output_cache/xxx/03_code_generation.py"]
        EXEC["cst_executor.py<br/>subprocess.run()"]
    end

    subgraph CSTPython["CST Python 3.6 (CST Bundled Interpreter)"]
        IMPORT["import cst.interface"]
        DE["de = DesignEnvironment()"]
        MWS["mws = de.new_mws()"]
        MOD["modeler = mws.modeler"]
        HIST["modeler.add_to_history(title, vba)<br/>-- Units, Materials, Geometry --<br/>-- Boundaries, Ports, Solver --"]
        SOLVE["modeler.run_solver()"]
        SAVE["mws.save(project.cst)"]
    end

    subgraph CST["CST Studio Suite 2022"]
        HISTORY["History Tree"]
        MODEL["3D Model"]
        SOLVER["FD Solver"]
        RESULTS["S-Parameters"]
    end

    AGENT -->|"Generate"| SCRIPT
    SCRIPT -->|"Execute via"| EXEC
    EXEC -->|"CST_PYTHON_EXE<br/>+ PYTHONPATH injection<br/>+ DLL PATH"| IMPORT
    IMPORT --> DE --> MWS --> MOD --> HIST
    HIST -->|"VBA commands"| HISTORY
    HISTORY -->|"Build"| MODEL
    HIST --> SOLVE
    SOLVE --> SOLVER
    SOLVER -->|"Compute"| RESULTS
    SOLVE --> SAVE

    style AGENT fill:#e8f5e9
    style CSTPython fill:#e3f2fd
    style CST fill:#fff3e0
```

---

## Figure 7: Parameter Sweep Execution (Python-Controlled Loop)

```mermaid
flowchart TD
    BUILD["Build Model<br/>(all geometry with parameter expressions:<br/>rotation angle = 'phi')"]
    
    BUILD --> LOOP_START["Start Sweep Loop<br/>sweep_values = [0, 22.5, 45, ..., 157.5]"]
    
    LOOP_START --> UPDATE["StoreParameter 'state' = current_value<br/>(Updates CST parameter table)"]
    
    UPDATE --> SOLVE["modeler.run_solver()<br/>(CST auto-detects parameter change,<br/>parametric rebuild, then solve)"]
    
    SOLVE --> EXPORT["Export S-parameters to<br/>results/S_params_state_N.txt<br/>(MUST export before next iteration!)"]
    
    EXPORT --> SAVE["mws.save(PROJECT_PATH)<br/>(Persist results)"]
    
    SAVE --> CHECK{"More sweep<br/>points?"}
    
    CHECK -->|"Yes"| UPDATE
    CHECK -->|"No"| DONE["Sweep Complete<br/>All results in results/ directory"]

    style BUILD fill:#e3f2fd
    style SOLVE fill:#fff3e0
    style EXPORT fill:#ffebee
```

---

## Figure 8: Intelligent Decision Examples

```mermaid
flowchart TD
    subgraph Scenario1["Scenario: Simple Rectangular Patch"]
        A1["Document Assessment:<br/>Simple structure, clear text params"] --> B1["Skip: extract_images<br/>Skip: extract_visual<br/>Skip: analyze_topology"]
        B1 --> C1["Direct: text_extract -> validate -> generate_code"]
    end

    subgraph Scenario2["Scenario: Text Extraction Failure"]
        A2["text_extract returns<br/>all 'unspecified'"] --> B2["Reflect: Strategy ineffective"]
        B2 --> C2["Switch to visual-first strategy:<br/>extract_images -> extract_visual"]
        C2 --> D2["Supplement with visual params"]
    end

    subgraph Scenario3["Scenario: Code Execution Error"]
        A3["run_cst_code fails<br/>(architecture error)"] --> B3["Reflect: Not a simple syntax fix"]
        B3 --> C3["Decision: Re-do topology analysis<br/>+ regenerate code from scratch"]
    end

    style Scenario1 fill:#e8f5e9
    style Scenario2 fill:#fff3e0
    style Scenario3 fill:#ffebee
```

---

## Usage Notes for Paper

1. **Fig 1** (System Architecture): Use as the main system overview figure
2. **Fig 2** (Plan-Execute-Reflect): Core technical contribution - the agent loop
3. **Fig 3** (Pipeline Flow): Detailed methodology figure showing all components
4. **Fig 4** (Model Routing): Supporting figure for multi-model design rationale
5. **Fig 5** (Feedback Loops): Highlight the closed-loop self-correction capability
6. **Fig 6** (CST Environment): Technical detail for reproducibility
7. **Fig 7** (Parameter Sweep): Implementation detail for simulation automation
8. **Fig 8** (Decision Examples): Demonstrate adaptive behavior vs fixed workflow

Recommended paper figure arrangement:
- Main text: Fig 1 + Fig 2 + Fig 3 (or combine 1&3)
- Method section: Fig 4 + Fig 5
- Implementation: Fig 6 + Fig 7
- Evaluation/Discussion: Fig 8 (compare adaptive vs fixed behavior)
