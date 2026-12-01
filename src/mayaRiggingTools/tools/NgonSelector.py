import importlib
import re
import mayaRiggingTools.core.mayaWidget
importlib.reload(mayaRiggingTools.core.mayaWidget)

from mayaRiggingTools.core.mayaWidget import QMayaWidget
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QMessageBox, QComboBox

import maya.cmds as mc


class NgonSelectorException(Exception):
    pass


def GetFaceVertices(face):
    # polyInfo returns e.g. "FACE      5:      0      1      3      2 \n"
    info = mc.polyInfo(face, faceToVertex=True)[0]
    return [int(v) for v in re.findall(r"\d+", info.split(":")[1])]


class NgonSelector:
    def __init__(self):
        self.meshes = []

    def CollectSelectedMeshes(self):
        # accept transforms, mesh shapes, or components (e.g. faces) of a mesh
        selection = mc.ls(sl=True, objectsOnly=True, long=True) or []
        meshes = []
        for obj in selection:
            if mc.objectType(obj) == "mesh":
                obj = mc.listRelatives(obj, parent=True, fullPath=True)[0]
            shapes = mc.listRelatives(obj, shapes=True, type="mesh", noIntermediate=True, fullPath=True) or []
            if shapes and obj not in meshes:
                meshes.append(obj)

        if not meshes:
            raise NgonSelectorException("Please select at least one polygon mesh.")

        self.meshes = meshes

    # polySelectConstraint "size" values
    SIZE_TRIANGLES = 1
    SIZE_QUADS = 2
    SIZE_NSIDED = 3

    def SelectFacesBySize(self, size):
        self.CollectSelectedMeshes()

        mc.select(self.meshes, replace=True)
        mc.selectMode(component=True)
        mc.selectType(polymeshFace=True)
        mc.select([f"{mesh}.f[*]" for mesh in self.meshes], replace=True)

        # keep only faces of the requested size (type 0x0008 = faces)
        mc.polySelectConstraint(mode=2, type=0x0008, size=size)
        mc.polySelectConstraint(disable=True)  # reset so the constraint doesn't affect later selections

        faces = mc.filterExpand(selectionMask=34, expand=True) or []  # 34 = polygon faces
        if not faces:
            # nothing found: go back to object mode with the original meshes selected
            mc.selectMode(object=True)
            mc.select(self.meshes, replace=True)
        return len(faces)

    def SelectNgons(self):
        return self.SelectFacesBySize(self.SIZE_NSIDED)

    def SelectTriangles(self):
        return self.SelectFacesBySize(self.SIZE_TRIANGLES)

    def SelectNonManifold(self):
        self.CollectSelectedMeshes()

        # polyInfo only takes one query flag per call, so query vertices and edges separately
        components = []
        for mesh in self.meshes:
            components += mc.polyInfo(mesh, nonManifoldVertices=True) or []
            components += mc.polyInfo(mesh, nonManifoldEdges=True) or []

        if not components:
            mc.selectMode(object=True)
            mc.select(self.meshes, replace=True)
            return 0

        mc.selectMode(component=True)
        mc.selectType(polymeshVertex=True, polymeshEdge=True)
        mc.select(components, replace=True)
        return len(mc.ls(sl=True, flatten=True))


class NgonFixer:
    """Steps through the selected ngons one at a time, fixing or skipping each.

    Face indices change whenever a face is triangulated, but vertex indices don't
    (triangulate/quadrangulate only add edges), so each queued ngon is stored as
    (mesh, vertex indices) and resolved back to its current face when needed.
    """

    def __init__(self):
        self.queue = []
        self.index = 0
        self.fixedCount = 0
        self.skippedCount = 0

    def Start(self):
        faces = mc.filterExpand(selectionMask=34, expand=True, fullPath=True) or []
        queue = []
        for face in faces:
            verts = GetFaceVertices(face)
            if len(verts) > 4:
                queue.append((face.split(".")[0], verts))

        if not queue:
            raise NgonSelectorException("No ngons are selected. Select ngon faces first (e.g. with Select > Ngons).")

        self.queue = queue
        self.index = 0
        self.fixedCount = 0
        self.skippedCount = 0
        self.FocusCurrent()

    def HasCurrent(self):
        return self.index < len(self.queue)

    def GetFacesInsideVerts(self, mesh, verts):
        # faces made only of these vertices: the ngon itself, or its pieces after fixing
        vertNames = [f"{mesh}.vtx[{v}]" for v in verts]
        faces = mc.polyListComponentConversion(vertNames, fromVertex=True, toFace=True, internal=True) or []
        return mc.ls(faces, flatten=True, long=True) or []

    def GetCurrentFace(self):
        mesh, verts = self.queue[self.index]
        if not mc.objExists(mesh):
            return None
        for face in self.GetFacesInsideVerts(mesh, verts):
            if set(GetFaceVertices(face)) == set(verts):
                return face
        return None

    def FocusCurrent(self):
        # move past queued ngons that no longer exist (e.g. edited or deleted by hand)
        while self.HasCurrent():
            face = self.GetCurrentFace()
            if face:
                mc.selectMode(component=True)
                mc.selectType(polymeshFace=True)
                mc.select(face, replace=True)
                mc.FrameSelected()
                return
            self.index += 1
        mc.select(clear=True)

    def FixCurrent(self):
        face = self.GetCurrentFace()
        if face:
            mesh, verts = self.queue[self.index]
            mc.undoInfo(openChunk=True, chunkName="FixNgon")
            try:
                mc.polyTriangulate(face)
                tris = self.GetFacesInsideVerts(mesh, verts)
                mc.polyQuad(tris, angle=30, keepGroupBorder=True, keepTextureBorders=True, worldSpace=True)
            finally:
                mc.undoInfo(closeChunk=True)
            self.fixedCount += 1
        self.index += 1
        self.FocusCurrent()

    def SkipCurrent(self):
        self.skippedCount += 1
        self.index += 1
        self.FocusCurrent()


class NgonSelectorWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.selector = NgonSelector()
        self.fixer = NgonFixer()
        self.setWindowTitle("Ngon Selector")

        self.masterLayout = QVBoxLayout()
        self.setLayout(self.masterLayout)

        self.masterLayout.addWidget(QLabel("Select one or more meshes, then press the button."))

        # each entry: (dropdown text, selector method, label used in the result message)
        self.selectionOptions = [
            ("Ngons", self.selector.SelectNgons, "ngon"),
            ("Triangles", self.selector.SelectTriangles, "triangle"),
            ("Non-Manifold Geometry", self.selector.SelectNonManifold, "non-manifold component"),
        ]

        self.faceTypeCombo = QComboBox()
        for text, _, _ in self.selectionOptions:
            self.faceTypeCombo.addItem(text)
        self.masterLayout.addWidget(self.faceTypeCombo)

        selectBtn = QPushButton("Select")
        selectBtn.clicked.connect(self.SelectBtnClicked)
        self.masterLayout.addWidget(selectBtn)

        self.resultLabel = QLabel("")
        self.masterLayout.addWidget(self.resultLabel)

        # --- ngon fixing ---
        self.masterLayout.addWidget(QLabel("Fix the selected ngons one at a time:"))

        startFixBtn = QPushButton("Fix Selected Ngons")
        startFixBtn.clicked.connect(self.StartFixBtnClicked)
        self.masterLayout.addWidget(startFixBtn)

        fixRow = QHBoxLayout()
        self.fixBtn = QPushButton("Fix")
        self.fixBtn.clicked.connect(self.FixBtnClicked)
        fixRow.addWidget(self.fixBtn)
        self.skipBtn = QPushButton("Skip")
        self.skipBtn.clicked.connect(self.SkipBtnClicked)
        fixRow.addWidget(self.skipBtn)
        self.masterLayout.addLayout(fixRow)

        self.fixStatusLabel = QLabel("")
        self.masterLayout.addWidget(self.fixStatusLabel)

        self.UpdateFixUI()

    def SelectBtnClicked(self):
        _, selectFn, label = self.selectionOptions[self.faceTypeCombo.currentIndex()]
        try:
            count = selectFn()
        except NgonSelectorException as e:
            QMessageBox.critical(self, "Error", f"{e}")
            return

        if count:
            self.resultLabel.setText(f"Selected {count} {label}(s).")
        else:
            self.resultLabel.setText(f"No {label}s found.")

    def StartFixBtnClicked(self):
        try:
            self.fixer.Start()
        except NgonSelectorException as e:
            QMessageBox.critical(self, "Error", f"{e}")
            return
        self.UpdateFixUI()

    def FixBtnClicked(self):
        self.fixer.FixCurrent()
        self.UpdateFixUI()

    def SkipBtnClicked(self):
        self.fixer.SkipCurrent()
        self.UpdateFixUI()

    def UpdateFixUI(self):
        active = self.fixer.HasCurrent()
        self.fixBtn.setEnabled(active)
        self.skipBtn.setEnabled(active)

        if active:
            self.fixStatusLabel.setText(f"Ngon {self.fixer.index + 1} of {len(self.fixer.queue)}")
        elif self.fixer.queue:
            self.fixStatusLabel.setText(f"Done: fixed {self.fixer.fixedCount}, skipped {self.fixer.skippedCount}.")
        else:
            self.fixStatusLabel.setText("")

    def GetWidgetHash(self):
        return "a3c1e6f2b9d84e7f9c0a5b6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f"


NgonSelectorWidget().show()
