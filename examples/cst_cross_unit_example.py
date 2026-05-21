import os
import sys
import traceback

from config import CST_PYTHON_PATHS


for path in CST_PYTHON_PATHS:
    if os.path.exists(path):
        sys.path.insert(0, path)
        break

try:
    import cst
    import cst.interface
except Exception as exc:
    print(f"Failed to import CST libraries: {exc}")
    raise


class MetasurfaceCrossUnit:
    """Standalone CST script for a seven-layer cross-shaped metasurface unit cell."""

    def __init__(self):
        self.cst = None
        self.mws = None
        self.modeler = None
        self.project_path = None
        self.is_initialized = False

        self.parameters = {
            "P": 8.0,
            "L": 5.0,
            "W": 1.0,
            "H_metal": 0.018,
            "H_diel": 2.0,
            "freq_min": 8.0,
            "freq_max": 12.0,
            "freq_center": 10.0,
            "port_distance": 12.0,
            "monitor_freqs": [9.0, 10.0, 11.0],
        }

        self.materials = {
            "copper": "Copper (annealed)",
            "f4b": "F4B",
            "vacuum": "Vacuum",
        }

        self.layer_stack = [
            {"type": "metal", "name": "Metal1", "z_start": "0"},
            {"type": "diel", "name": "Diel1", "z_start": "H_metal"},
            {"type": "metal", "name": "Metal2", "z_start": "H_metal + H_diel"},
            {"type": "diel", "name": "Diel2", "z_start": "2*H_metal + H_diel"},
            {"type": "metal", "name": "Metal3", "z_start": "2*H_metal + 2*H_diel"},
            {"type": "diel", "name": "Diel3", "z_start": "3*H_metal + 2*H_diel"},
            {"type": "metal", "name": "Metal4", "z_start": "3*H_metal + 3*H_diel"},
        ]

        self.total_height = 4 * self.parameters["H_metal"] + 3 * self.parameters["H_diel"]

    def initialize_cst(self, project_name="CrossMetasurfaceUnit"):
        try:
            print("\n" + "=" * 60)
            print("Initializing CST design environment...")
            print("=" * 60)

            self.cst = cst.interface.DesignEnvironment()
            self.mws = self.cst.new_mws()
            self.modeler = self.mws.modeler

            script_dir = os.path.dirname(os.path.abspath(__file__))
            project_dir = os.path.join(script_dir, "generated_projects")
            os.makedirs(project_dir, exist_ok=True)

            self.project_path = os.path.join(project_dir, f"{project_name}.cst")
            print(f"Saving project to: {self.project_path}")
            self.mws.save(self.project_path)

            self.is_initialized = True
            print("CST design environment initialized successfully")
            return True
        except Exception as exc:
            print(f"CST initialization failed: {exc}")
            return False

    def check_parameter_constraints(self):
        print("\n" + "=" * 60)
        print("Checking parameter constraints...")
        print("=" * 60)

        period = self.parameters["P"]
        arm_length = self.parameters["L"]
        arm_width = self.parameters["W"]
        max_radius = max(arm_length / 2 + arm_width / 2, arm_width / 2)
        gap = period / 2 - max_radius

        print(f"Unit period P = {period} mm")
        print(f"Cross arm length L = {arm_length} mm")
        print(f"Cross arm width W = {arm_width} mm")
        print(f"Maximum cross radius = {max_radius:.3f} mm")
        print(f"Edge gap = {gap:.3f} mm")

        if gap < 0.1:
            print(f"Warning: edge gap ({gap:.3f} mm) is below the recommended minimum (0.1 mm)")
            print("Consider reducing the cross arm length or width")
            return False
        if gap < 0.5:
            print(f"Notice: edge gap ({gap:.3f} mm) is small but still simulation-feasible")
            print("Fabrication may require a larger gap")
            return True

        print(f"Constraint check passed: edge gap = {gap:.3f} mm")
        return True

    def set_units(self):
        try:
            print("\nSetting unit system...")
            line_break = "\n"
            command = [
                "With Units",
                '.Geometry "mm"',
                '.Frequency "GHz"',
                '.Time "ns"',
                "End With",
            ]
            self.modeler.add_to_history("define units", line_break.join(command))
            print("Unit system configured")
            return True
        except Exception as exc:
            print(f"Unit setup failed: {exc}")
            return False

    def store_parameters(self):
        try:
            print("\nStoring parameters in the CST project...")
            for param_name, param_value in self.parameters.items():
                if isinstance(param_value, (int, float)):
                    command = f'StoreParameter "{param_name}", "{param_value}"'
                    self.modeler.add_to_history(f"StoreParameter_{param_name}", command)
                    print(f"  {param_name} = {param_value}")

            for index, freq in enumerate(self.parameters["monitor_freqs"]):
                command = f'StoreParameter "monitor_freq_{index + 1}", "{freq}"'
                self.modeler.add_to_history(f"StoreParameter_monitor_{index + 1}", command)

            print("Parameters stored successfully")
            return True
        except Exception as exc:
            print(f"Parameter storage failed: {exc}")
            return False

    def define_materials(self):
        try:
            print("\n" + "=" * 60)
            print("Defining materials...")
            print("=" * 60)

            line_break = "\n"
            print("Using CST built-in material: Copper (annealed)")
            print("Defining F4B dielectric material...")
            command = [
                "With Material",
                ".Reset",
                '.Name "F4B"',
                '.Folder ""',
                '.FrqType "all"',
                '.Type "Normal"',
                '.SetMaterialUnit "GHz", "mm"',
                '.Epsilon "2.2"',
                '.Mu "1.0"',
                '.Kappa "0.0"',
                '.TanD "0.001"',
                '.TanDFreq "10.0"',
                '.TanDGiven "True"',
                '.TanDModel "ConstTanD"',
                '.KappaM "0.0"',
                '.TanDM "0.0"',
                '.TanDMFreq "0.0"',
                '.TanDMGiven "False"',
                '.TanDMModel "ConstKappa"',
                '.DispModelEps "None"',
                '.DispModelMu "None"',
                '.DispersiveFittingSchemeEps "General 1st"',
                '.DispersiveFittingSchemeMu "General 1st"',
                '.UseGeneralDispersionEps "False"',
                '.UseGeneralDispersionMu "False"',
                '.Rho "0.0"',
                '.ThermalType "Normal"',
                '.ThermalConductivity "0.20"',
                '.SetActiveMaterial "all"',
                '.Colour "0.6", "0.6", "0.6"',
                '.Wireframe "False"',
                '.Transparency "0"',
                '.Create',
                'End With',
            ]
            self.modeler.add_to_history("define material: F4B", line_break.join(command))
            print("F4B material defined successfully")
            return True
        except Exception as exc:
            print(f"Material definition failed: {exc}")
            return False

    def create_cross_shape(self, cross_name, component_name, material_name, z_range):
        try:
            z_min, z_max = z_range
            line_break = "\n"
            print(f"  Creating cross shape: {cross_name}, Z range: [{z_min:.3f}, {z_max:.3f}] mm")

            command_x = [
                'With Brick',
                '.Reset',
                f'.Name "{cross_name}_arm_x"',
                f'.Component "{component_name}"',
                f'.Material "{material_name}"',
                '.Xrange "-L/2","L/2"',
                '.Yrange "-W/2","W/2"',
                f'.Zrange "{z_min}","{z_max}"',
                '.Create',
                'End With',
            ]
            self.modeler.add_to_history(
                f"define brick:{component_name}:{cross_name}_arm_x",
                line_break.join(command_x),
            )

            command_y = [
                'With Brick',
                '.Reset',
                f'.Name "{cross_name}_arm_y"',
                f'.Component "{component_name}"',
                f'.Material "{material_name}"',
                '.Xrange "-W/2","W/2"',
                '.Yrange "-L/2","L/2"',
                f'.Zrange "{z_min}","{z_max}"',
                '.Create',
                'End With',
            ]
            self.modeler.add_to_history(
                f"define brick:{component_name}:{cross_name}_arm_y",
                line_break.join(command_y),
            )

            command_add = [
                'Solid.Add',
                f'"{component_name}:{cross_name}_arm_x"',
                f'"{component_name}:{cross_name}_arm_y"',
            ]
            self.modeler.add_to_history(
                f"boolean add:{component_name}:{cross_name}",
                line_break.join(command_add),
            )
            return True
        except Exception as exc:
            print(f"Cross-shape creation failed: {exc}")
            return False

    def create_layer_stack(self):
        try:
            print("\n" + "=" * 60)
            print("Creating seven-layer stack...")
            print("=" * 60)
            line_break = "\n"
            metal_thickness = self.parameters["H_metal"]
            dielectric_thickness = self.parameters["H_diel"]

            for index, layer in enumerate(self.layer_stack):
                z_start_expr = layer["z_start"]
                if isinstance(z_start_expr, (int, float)):
                    z_start = float(z_start_expr)
                else:
                    z_start = eval(
                        z_start_expr.replace("H_metal", str(metal_thickness)).replace(
                            "H_diel", str(dielectric_thickness)
                        )
                    )

                if layer["type"] == "metal":
                    z_end = z_start + metal_thickness
                    material = self.materials["copper"]
                    print(f"\nCreating layer {index + 1}: {layer['name']} (metal)")
                    print(f"  Z range: [{z_start:.3f}, {z_end:.3f}] mm")
                    self.create_cross_shape(f"cross_{index + 1}", "Metals", material, (z_start, z_end))
                else:
                    z_end = z_start + dielectric_thickness
                    material = self.materials["f4b"]
                    print(f"\nCreating layer {index + 1}: {layer['name']} (dielectric)")
                    print(f"  Z range: [{z_start:.3f}, {z_end:.3f}] mm")
                    command = [
                        'With Brick',
                        '.Reset',
                        f'.Name "{layer['name']}"',
                        '.Component "Dielectrics"',
                        f'.Material "{material}"',
                        '.Xrange "-P/2","P/2"',
                        '.Yrange "-P/2","P/2"',
                        f'.Zrange "{z_start}","{z_end}"',
                        '.Create',
                        'End With',
                    ]
                    self.modeler.add_to_history(
                        f"define brick:Dielectrics:{layer['name']}",
                        line_break.join(command),
                    )

            print("\nLayer stack created successfully")
            print(f"  Total structure height: {self.total_height:.3f} mm")
            print("  Metal layers: 4")
            print("  Dielectric layers: 3")
            return True
        except Exception as exc:
            print(f"Layer-stack creation failed: {exc}")
            traceback.print_exc()
            return False

    def set_solver_type(self):
        try:
            print("\nSetting solver type...")
            self.modeler.add_to_history("change solver type", 'ChangeSolverType "HF Frequency Domain"')
            print("Solver type set to HF Frequency Domain")
            return True
        except Exception as exc:
            print(f"Solver setup failed: {exc}")
            return False

    def set_frequency_range(self):
        try:
            print("\nSetting frequency range...")
            freq_min = self.parameters["freq_min"]
            freq_max = self.parameters["freq_max"]
            command = f'Solver.FrequencyRange "{freq_min:.1f}","{freq_max:.1f}"'
            self.modeler.add_to_history("define frequency range", command)
            print(f"Frequency range: {freq_min:.1f} - {freq_max:.1f} GHz")
            return True
        except Exception as exc:
            print(f"Frequency-range setup failed: {exc}")
            return False

    def set_background(self):
        try:
            print("\nSetting background...")
            port_distance = self.parameters["port_distance"]
            line_break = "\n"
            command = [
                'With Background',
                '.ResetBackground',
                '.XminSpace "0.0"',
                '.XmaxSpace "0.0"',
                '.YminSpace "0.0"',
                '.YmaxSpace "0.0"',
                f'.ZminSpace "{port_distance}"',
                f'.ZmaxSpace "{port_distance}"',
                '.ApplyInAllDirections "False"',
                '.Type "Normal"',
                'End With',
            ]
            self.modeler.add_to_history("define background", line_break.join(command))
            print(f"Background configured. Port distance: ±{port_distance} mm")
            return True
        except Exception as exc:
            print(f"Background setup failed: {exc}")
            return False

    def set_boundary_conditions(self):
        try:
            print("\nSetting boundary conditions...")
            line_break = "\n"
            command = [
                'With Boundary',
                '.Xmin "unit cell"',
                '.Xmax "unit cell"',
                '.Ymin "unit cell"',
                '.Ymax "unit cell"',
                '.Zmin "open"',
                '.Zmax "open"',
                '.Xsymmetry "none"',
                '.Ysymmetry "none"',
                '.Zsymmetry "none"',
                '.ApplyInAllDirections "False"',
                '.XPeriodicShift "0.0"',
                '.YPeriodicShift "0.0"',
                '.ZPeriodicShift "0.0"',
                '.PeriodicUseConstantAngles "False"',
                '.SetPeriodicBoundaryAngles "0.0", "0.0"',
                '.SetPeriodicBoundaryAnglesDirection "outward"',
                '.UnitCellFitToBoundingBox "True"',
                '.UnitCellDs1 "0.0"',
                '.UnitCellDs2 "0.0"',
                '.UnitCellAngle "90.0"',
                'End With',
            ]
            self.modeler.add_to_history("define boundaries", line_break.join(command))
            print("Boundary conditions configured")
            print("  X/Y: periodic unit cell")
            print("  Z: open")
            return True
        except Exception as exc:
            print(f"Boundary-condition setup failed: {exc}")
            return False

    def set_floquet_ports(self):
        try:
            print("\nSetting Floquet ports...")
            port_distance = self.parameters["port_distance"]
            line_break = "\n"
            command = [
                'With FloquetPort',
                '.Reset',
                '.SetDialogTheta "0"',
                '.SetDialogPhi "0"',
                '.SetPolarizationIndependentOfScanAnglePhi "0.0", "False"',
                '.SetSortCode "+beta/pw"',
                '.SetCustomizedListFlag "False"',
                '.Port "Zmin"',
                '.SetNumberOfModesConsidered "2"',
                f'.SetDistanceToReferencePlane "-{port_distance}"',
                '.SetUseCircularPolarization "False"',
                '.Port "Zmax"',
                '.SetNumberOfModesConsidered "2"',
                f'.SetDistanceToReferencePlane "-{port_distance}"',
                '.SetUseCircularPolarization "False"',
                'End With',
            ]
            self.modeler.add_to_history("define Floquet port boundaries", line_break.join(command))
            print("Floquet ports configured")
            print("  Port locations: Zmin and Zmax")
            print(f"  Reference-plane distance: {port_distance} mm")
            print("  Number of modes: 2")
            print("  Incidence angle: Theta=0°, Phi=0° (normal incidence)")
            return True
        except Exception as exc:
            print(f"Floquet-port setup failed: {exc}")
            return False

    def set_solver_settings(self):
        try:
            print("\nSetting solver parameters...")
            line_break = "\n"
            command = [
                'With FDSolver',
                '.Reset',
                '.SetMeshType "Hex"',
                '.AutoNormImpedance "False"',
                '.NormingImpedance "50"',
                '.ActivateSensitivityAnalysis "False"',
                '.UseDistributedComputing "False"',
                '.UseParallelization "True"',
                '.MaximumNumberOfCPUDevices "0"',
                '.MinimumNumberOfCPUDevices "0"',
                '.SetShield "PEC"',
                '.SetShieldType "None"',
                '.StoreResultsInCache "True"',
                '.UseHelmholtzEquation "True"',
                '.SetCreateSMatrix "True"',
                '.SetCreateSMatrixOnly "False"',
                '.SetSMatrixSamplingRange "False"',
                '.SetSMatrixSymmetry "False"',
                '.SetUseFastRCSSweep "False"',
                '.SweepWeightEvanescent "1.0"',
                '.SetAccuracyEnhanced "False"',
                '.SetAccuracyGH "0.0001"',
                '.SweepConsiderAll "True"',
                '.SweepError "1e-3"',
                '.SweepMinimumSamples "3"',
                '.SweepConsiderAll "False"',
                '.SweepConsiderProp "False"',
                '.SweepConsiderEvan "True"',
                '.SweepMinFreqScale "1.0"',
                '.SweepWeightEvanescent "1.0"',
                '.UseDoublePrecision "True"',
                '.MixedOrderSweep "False"',
                '.SetUseDoublePrecision "True"',
                '.SetUseMixedOrder "False"',
                '.SetPreconditionerAccuracy "0.15"',
                '.UseIEGroundPlane "False"',
                '.SetUseIEGroundPlane "False"',
                '.UseRobustSMatrixSweepMode "True"',
                '.SetRobustSMatrixSweepMode "True"',
                '.SetRobustSMatrixSweepModeGerm "0"',
                '.SetRobustSMatrixSweepModeMaxPass "20"',
                '.SetRobustSMatrixSweepModeMaxIter "10"',
                '.SetRobustSMatrixSweepModeConvergence "1e-3"',
                '.SetRobustSMatrixSweepModeThreshold "1e-6"',
                'End With',
            ]
            self.modeler.add_to_history("define FDSolver settings", line_break.join(command))
            print("Solver parameters configured")
            return True
        except Exception as exc:
            print(f"Solver-parameter setup failed: {exc}")
            return False

    def add_monitors(self):
        try:
            print("\nAdding field monitors...")
            line_break = "\n"
            s_parameter_monitor = [
                'With Monitor',
                '.Reset',
                '.Name "s-parameter"',
                '.Dimension "Volume"',
                '.Domain "Frequency"',
                '.FieldType "Smatrix"',
                '.Frequency "10.0"',
                '.UseSubvolume "False"',
                '.Create',
                'End With',
            ]
            self.modeler.add_to_history("define s-parameter monitor", line_break.join(s_parameter_monitor))
            print("S-parameter monitor added")

            for index, freq in enumerate(self.parameters["monitor_freqs"]):
                command = [
                    'With Monitor',
                    '.Reset',
                    f'.Name "e-field_{index + 1}"',
                    '.Dimension "Volume"',
                    '.Domain "Frequency"',
                    '.FieldType "Efield"',
                    f'.Frequency "{freq}"',
                    '.UseSubvolume "False"',
                    '.Create',
                    'End With',
                ]
                self.modeler.add_to_history(
                    f"define e-field monitor {index + 1}",
                    line_break.join(command),
                )
                print(f"  E-field monitor @ {freq} GHz")
            return True
        except Exception as exc:
            print(f"Monitor setup failed: {exc}")
            return False

    def zoom_to_structure(self):
        try:
            print("\nZooming to structure...")
            self.modeler.add_to_history("ZoomToStructure", "Plot.ZoomToStructure")
            print("View zoom completed")
            return True
        except Exception as exc:
            print(f"View zoom failed: {exc}")
            return False

    def save_project(self):
        try:
            print("\n" + "=" * 60)
            print("Saving project...")
            print("=" * 60)
            if not self.project_path:
                print("Project path is undefined")
                return False
            self.mws.save(self.project_path)
            print(f"Project saved to: {self.project_path}")
            return True
        except Exception as exc:
            print(f"Project save failed: {exc}")
            return False

    def print_summary(self):
        print("\n" + "=" * 80)
        print("Cross-shaped metasurface unit-cell modeling summary")
        print("=" * 80)
        print("\n1. Structure parameters:")
        print(f"   - Unit period: {self.parameters['P']} mm")
        print(f"   - Cross arm length: {self.parameters['L']} mm")
        print(f"   - Cross arm width: {self.parameters['W']} mm")
        print("\n2. Layer stack (seven alternating layers):")
        print(f"   - Metal thickness: {self.parameters['H_metal'] * 1000:.1f} μm")
        print(f"   - Dielectric thickness: {self.parameters['H_diel']} mm")
        print(f"   - Total structure height: {self.total_height:.3f} mm")
        print("\n3. Material properties:")
        print(f"   - Metal material: {self.materials['copper']}")
        print("   - Dielectric material: F4B (ε_r=2.2, tanδ=0.001)")
        print("\n4. Simulation setup:")
        print(f"   - Frequency range: {self.parameters['freq_min']} - {self.parameters['freq_max']} GHz")
        print("   - Boundary conditions: X/Y periodic, Z open")
        print("   - Excitation: Floquet ports (normal incidence)")
        print(f"   - Port distance: ±{self.parameters['port_distance']} mm")
        print("\n5. Monitor setup:")
        print("   - S-parameter monitor @ 10 GHz")
        for index, freq in enumerate(self.parameters['monitor_freqs']):
            print(f"   - E-field monitor {index + 1} @ {freq} GHz")
        print(f"\n6. Project file: {self.project_path}")
        print("\n" + "=" * 80)
        print("Modeling completed. You can further adjust parameters or run the simulation in CST Studio Suite.")
        print("=" * 80)

    def run_full_modeling(self):
        try:
            if not self.check_parameter_constraints():
                print("Warning: parameter constraints did not pass")
                print("Continuing may produce unrealistic results")
                response = input("Continue? (y/n): ")
                if response.lower() != "y":
                    print("Modeling cancelled")
                    return False

            steps = [
                self.initialize_cst,
                self.set_units,
                self.store_parameters,
                self.define_materials,
                self.create_layer_stack,
                self.set_solver_type,
                self.set_frequency_range,
                self.set_background,
                self.set_boundary_conditions,
                self.set_floquet_ports,
                self.set_solver_settings,
                self.add_monitors,
                self.zoom_to_structure,
                self.save_project,
            ]
            for step in steps:
                if not step():
                    return False

            self.print_summary()
            return True
        except Exception as exc:
            print(f"\nModeling failed with an error: {exc}")
            traceback.print_exc()
            return False

    def cleanup(self):
        try:
            print("\nCleaning up resources...")
            print("The CST process remains open. Please close CST manually if needed.")
        except Exception as exc:
            print(f"Cleanup failed: {exc}")


def main():
    print("=" * 80)
    print("CST Studio Suite 2022 - Cross-shaped metasurface unit-cell script")
    print("Version: 1.0")
    print("Function: Create a seven-layer alternating metal-dielectric cross-shaped unit cell")
    print("=" * 80)

    metasurface = MetasurfaceCrossUnit()
    success = metasurface.run_full_modeling()

    if success:
        print("\n" + "=" * 80)
        print("Modeling workflow completed successfully")
        print("=" * 80)
        print("\nThe CST process remains open. Please close CST manually when finished.")
        input("Press Enter to exit the script while keeping CST open...")
        metasurface.cleanup()
    else:
        print("\n" + "=" * 80)
        print("Modeling workflow failed. Please inspect the error messages above.")
        print("=" * 80)
        input("Press Enter to exit the script...")


if __name__ == "__main__":
    main()
