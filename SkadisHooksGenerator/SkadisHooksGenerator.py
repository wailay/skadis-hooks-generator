"""Fusion add-in: SOLID > CREATE > SKADIS Hooks Generator puts a centered grid of SKADIS hooks on a planar face."""

import os
import traceback

import adsk.core
import adsk.fusion

CMD_ID = "skadisHooksCommand"
PANEL_ID = "SolidCreatePanel"
RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources")
_handlers = []
# Fusion also validates while the preview is applied, and the previewed hooks make the picked face fail its own
# check. So geometry is checked only while the timeline is as long as when the command started.
_dialog = {"valid": False, "timeline": 0}


def _ui():
    return adsk.core.Application.get().userInterface


def _timeline_count():
    design = adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct)
    return design.timeline.count if design.designType == adsk.fusion.DesignTypes.ParametricDesignType else 0


def _report_errors(notify):
    def wrapped(self, args):
        try:
            notify(self, args)
        except Exception:
            _ui().messageBox(f"SKADIS Hooks Generator failed:\n{traceback.format_exc()}")
    return wrapped


def _plan(inputs):
    """The dialog's values -> (face, spec, layout, frame, errors)."""
    from . import fusion_build as fb, hook_geometry as hg  # loaded on first use: keeps Fusion startup fast
    faces, ups = inputs.itemById("face"), inputs.itemById("up")
    face = faces.selection(0).entity if faces.selectionCount else None
    if face is None:
        return None, None, None, None, ["Pick a planar face."]
    try:
        spec, lay, frame, errors = fb.plan(
            face, hg.Mount(inputs.itemById("mount").selectedItem.name), inputs.itemById("bottom").value,
            inputs.itemById("cols").value, inputs.itemById("rows").value,
            ups.selection(0).entity if ups.selectionCount else None, inputs.itemById("flip").value,
            None if inputs.itemById("spread").value else inputs.itemById("spacing").value,
            inputs.itemById("staggered").value,
            # +s points left when looking at the picked face; the input counts to the right
            (-inputs.itemById("offset_h").value * 10, inputs.itemById("offset_v").value * 10))
    except ValueError as e:
        return face, None, None, None, [str(e)]
    return face, spec, lay, frame, errors


def _build(inputs):
    from . import fusion_build as fb
    face, spec, lay, frame, errors = _plan(inputs)
    if errors:
        return errors
    return fb.build(face, spec, lay.origins, frame)


class _Validate(adsk.core.ValidateInputsEventHandler):
    @_report_errors
    def notify(self, args):
        if _timeline_count() == _dialog["timeline"]:
            errors = _plan(args.inputs)[4]
            args.inputs.itemById("errors").text = "\n".join(errors)
            _dialog["valid"] = not errors
        args.areInputsValid = _dialog["valid"]


class _InputChanged(adsk.core.InputChangedEventHandler):
    @_report_errors
    def notify(self, args):
        if args.input.id == "spread":
            args.inputs.itemById("spacing").isEnabled = not args.input.value
        elif args.input.id == "mount":
            from . import hook_geometry as hg
            joined = args.input.selectedItem.name == hg.Mount.JOINED.value
            for name in ("offset_v", "offset_h"):
                args.inputs.itemById(name).isEnabled = joined


class _Preview(adsk.core.CommandEventHandler):
    @_report_errors
    def notify(self, args):
        inputs = args.command.commandInputs
        inputs.itemById("errors").text = "\n".join(_build(inputs))


class _Execute(adsk.core.CommandEventHandler):
    @_report_errors
    def notify(self, args):
        warnings = _build(args.command.commandInputs)
        if warnings:
            _ui().messageBox("SKADIS Hooks Generator:\n" + "\n".join(warnings))


class _Created(adsk.core.CommandCreatedEventHandler):
    @_report_errors
    def notify(self, args):
        from . import hook_geometry as hg
        cmd = args.command
        cmd.setDialogSize(360, 0)  # height 0: fit the inputs
        inputs = cmd.commandInputs
        face = inputs.addSelectionInput("face", "Face", "Planar face to put the hooks on")
        face.addSelectionFilter("PlanarFaces")
        face.setSelectionLimits(1, 1)
        inputs.addIntegerSpinnerCommandInput("cols", "Columns", 1, 50, 1, 1)
        inputs.addIntegerSpinnerCommandInput("rows", "Rows", 1, 50, 1, 1)
        spacing = inputs.addIntegerSpinnerCommandInput("spacing", "Spacing", 1, 50, 1, 1)
        spacing.tooltip = "Board holes between neighbouring columns: 1 = 40 mm apart, 2 = 80 mm, ..."
        inputs.addBoolValueInput("spread", "Spread to edges", True, "", False)
        staggered = inputs.addBoolValueInput("staggered", "Staggered rows", True, "", False)
        staggered.tooltip = ("Rows 20 mm apart on the board's offset holes, every other row shifted sideways, "
                             "instead of 40 mm apart in straight columns. Joined hooks only.")
        for name, label, tip in (
                ("offset_v", "Vertical offset", "Moves the hooks up (+) or down (-) from the middle of the face. "
                 "On a short face without the bottom insert, higher is steadier."),
                ("offset_h", "Horizontal offset", "Moves the hooks right (+) or left (-) from the middle, looking at "
                 "the picked face.")):
            offset = inputs.addValueInput(name, label, "mm", adsk.core.ValueInput.createByReal(0))
            offset.tooltip = tip + " Joined hooks only."
        mount = inputs.addDropDownCommandInput("mount", "Mount", adsk.core.DropDownStyles.TextListDropDownStyle)
        for m in hg.Mount:
            mount.listItems.add(m.value, m is hg.Mount.JOINED)
        inputs.addBoolValueInput("bottom", "Bottom insert", True, "", True)
        up = inputs.addSelectionInput("up", "Up direction", "Optional linear edge pointing up the face")
        up.addSelectionFilter("LinearEdges")
        up.setSelectionLimits(0, 1)
        inputs.addBoolValueInput("flip", "Flip up", True, "", False)
        inputs.addTextBoxCommandInput("errors", "Messages", "", 4, True)
        _dialog.update(valid=False, timeline=_timeline_count())
        for event, handler in ((cmd.validateInputs, _Validate()), (cmd.executePreview, _Preview()),
                               (cmd.execute, _Execute()), (cmd.inputChanged, _InputChanged())):
            event.add(handler)
            _handlers.append(handler)


def _remove():
    ui = _ui()
    control = ui.allToolbarPanels.itemById(PANEL_ID).controls.itemById(CMD_ID)
    if control:
        control.deleteMe()
    cmd_def = ui.commandDefinitions.itemById(CMD_ID)
    if cmd_def:
        cmd_def.deleteMe()
    _handlers.clear()


def run(_context):
    try:
        _remove()
        ui = _ui()
        cmd_def = ui.commandDefinitions.addButtonDefinition(
            CMD_ID, "SKADIS Hooks Generator", "Add a centered grid of SKADIS pegboard hooks to a planar face.", RESOURCES)
        created = _Created()
        cmd_def.commandCreated.add(created)
        _handlers.append(created)
        ui.allToolbarPanels.itemById(PANEL_ID).controls.addCommand(cmd_def)
    except Exception:
        _ui().messageBox(f"SKADIS Hooks Generator failed to start:\n{traceback.format_exc()}")


def stop(_context):
    try:
        _remove()
    except Exception:
        _ui().messageBox(f"SKADIS Hooks Generator failed to stop:\n{traceback.format_exc()}")
