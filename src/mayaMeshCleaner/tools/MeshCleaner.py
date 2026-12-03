import importlib
import re
import mayaMeshCleaner.core.mayaWidget
importlib.reload(mayaMeshCleaner.core.mayaWidget)

from mayaMeshCleaner.core.mayaWidget import QMayaWidget
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QMessageBox, QComboBox, QSlider

import maya.cmds as mc
import maya.mel as mel
import maya.api.OpenMaya as om2


class MeshCleanerException(Exception):
    pass


def GetFaceVertices(face):
    # polyInfo returns e.g. "FACE      5:      0      1      3      2 \n"
    info = mc.polyInfo(face, faceToVertex=True)[0]
    return [int(v) for v in re.findall(r"\d+", info.split(":")[1])]


def GetFaceIndex(face):
    # "|pCube1.f[12]" -> 12
    return int(re.search(r"\.f\[(\d+)\]$", face).group(1))


def GetFaceCenters(mesh):
    """Returns the object-space center of every face of `mesh`, rounded so they can be compared
    before and after an edit. Uses the API because querying faces one by one with cmds is slow."""
    selectionList = om2.MSelectionList()
    selectionList.add(mesh)
    faceIter = om2.MItMeshPolygon(selectionList.getDagPath(0))
    centers = []
    while not faceIter.isDone():
        center = faceIter.center(om2.MSpace.kObject)
        centers.append((round(center.x, 4), round(center.y, 4), round(center.z, 4)))
        faceIter.next()
    return centers


class MeshCleaner:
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
            raise MeshCleanerException("Please select at least one polygon mesh.")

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

    def SelectQuads(self):
        return self.SelectFacesBySize(self.SIZE_QUADS)

    def GetNonManifoldComponents(self):
        # polyInfo only takes one query flag per call, so query vertices and edges separately
        components = []
        for mesh in self.meshes:
            components += mc.polyInfo(mesh, nonManifoldVertices=True) or []
            components += mc.polyInfo(mesh, nonManifoldEdges=True) or []
        return components

    def CountNonManifold(self):
        components = self.GetNonManifoldComponents()
        return len(mc.ls(components, flatten=True)) if components else 0

    def SelectNonManifold(self):
        self.CollectSelectedMeshes()

        components = self.GetNonManifoldComponents()

        if not components:
            mc.selectMode(object=True)
            mc.select(self.meshes, replace=True)
            return 0

        mc.selectMode(component=True)
        mc.selectType(polymeshVertex=True, polymeshEdge=True)
        mc.select(components, replace=True)
        return len(mc.ls(sl=True, flatten=True))

    # polyCleanupArgList version 4 takes 18 string arguments:
    #  0 all meshes (0 = selection only)   1 operation (1 = clean up, 2 = select only)
    #  2 keep construction history          3-8 face checks (quads, n-sided, concave, holed, non-planar, zero area)
    #  9 zero-area tolerance               10/11 zero-length edges + tolerance
    # 12/13 zero-area UVs + tolerance      14 shared UVs
    # 15 non-manifold (1 = normals and geometry, 2 = geometry only)
    # 16 lamina faces                      17 invalid components
    CLEANUP_NONMANIFOLD = ["0", "1", "1", "0", "0", "0", "0", "0", "0", "1e-05",
                           "0", "1e-05", "0", "1e-05", "0", "1", "0", "0"]

    def FixNonManifold(self):
        """Runs Maya's Mesh > Cleanup non-manifold fix on the selected meshes.
        Returns (count before, count after)."""
        self.CollectSelectedMeshes()

        before = self.CountNonManifold()
        if before:
            # cleanup works on the object selection, so switch to object mode first
            mc.selectMode(object=True)
            mc.select(self.meshes, replace=True)
            args = ",".join(f'"{a}"' for a in self.CLEANUP_NONMANIFOLD)
            mc.undoInfo(openChunk=True, chunkName="FixNonManifold")
            try:
                mel.eval(f"polyCleanupArgList 4 {{ {args} }}")
            finally:
                mc.undoInfo(closeChunk=True)
                mc.polySelectConstraint(disable=True)

        mc.selectMode(object=True)
        mc.select(self.meshes, replace=True)
        return before, self.CountNonManifold()

    def CountFaces(self):
        return sum(mc.polyEvaluate(mesh, face=True) for mesh in self.meshes)

    def GetSelectedFacesByMesh(self):
        """Returns {mesh transform (long name): [face components]} for the selected faces."""
        faces = mc.filterExpand(selectionMask=34, expand=False, fullPath=True) or []  # 34 = polygon faces
        byMesh = {}
        for face in faces:
            node, component = face.split(".", 1)
            if mc.objectType(node) == "mesh":
                node = mc.listRelatives(node, parent=True, fullPath=True)[0]
            node = mc.ls(node, long=True)[0]
            byMesh.setdefault(node, []).append(f"{node}.{component}")
        return byMesh

    def ReducePolygons(self, percentage):
        """Removes roughly `percentage` percent of the faces on each selected mesh.
        If faces are selected on a mesh, only those faces are reduced; meshes selected
        as whole objects are reduced entirely.
        Returns (face count before, face count after, number of selected faces reduced)."""
        facesByMesh = self.GetSelectedFacesByMesh()
        self.CollectSelectedMeshes()

        if self.CountNonManifold():
            raise MeshCleanerException("The selected meshes have non-manifold geometry, which polygon reduction "
                                        "can't handle. Fix it first (Non-Manifold Geometry > Fix Selected).")

        selectedFaceCount = sum(len(mc.ls(faces, flatten=True)) for faces in facesByMesh.values())

        # polyReduce renumbers faces, so the old selection can't simply be reselected afterwards.
        # Unselected faces are left untouched, though, so remember their centers: after the reduce,
        # any face whose center isn't one of them belongs to the reduced region.
        unselectedCenters = {}
        for mesh, faces in facesByMesh.items():
            selectedIndices = {GetFaceIndex(face) for face in mc.ls(faces, flatten=True)}
            unselectedCenters[mesh] = {center for i, center in enumerate(GetFaceCenters(mesh))
                                       if i not in selectedIndices}

        before = self.CountFaces()
        mc.undoInfo(openChunk=True, chunkName="ReducePolygons")
        try:
            for mesh in self.meshes:
                # reduce only the selected faces of this mesh, or the whole mesh if none are selected;
                # keepBorder also keeps the edge between selected and unselected faces, so no cracks appear
                target = facesByMesh.get(mesh, mesh)
                # version 1 is the newer reduce algorithm; termination 0 = stop at a percentage
                mc.polyReduce(target, version=1, termination=0, percentage=percentage,
                              keepQuadsWeight=1.0, keepBorder=True, keepHardEdge=True)
        except RuntimeError as e:
            raise MeshCleanerException(f"Polygon reduction failed: {e}")
        finally:
            mc.undoInfo(closeChunk=True)

        if facesByMesh:
            # reselect the reduced region so it can be reduced again; meshes that were selected
            # as whole objects stay selected as objects
            regionFaces = []
            for mesh, keptCenters in unselectedCenters.items():
                regionFaces += [f"{mesh}.f[{i}]" for i, center in enumerate(GetFaceCenters(mesh))
                                if center not in keptCenters]
            wholeMeshes = [mesh for mesh in self.meshes if mesh not in facesByMesh]
            mc.selectMode(component=True)
            mc.selectType(polymeshFace=True)
            mc.select(regionFaces, replace=True)
            if wholeMeshes:
                mc.select(wholeMeshes, add=True)
        else:
            mc.selectMode(object=True)
            mc.select(self.meshes, replace=True)
        return before, self.CountFaces(), selectedFaceCount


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

        # During a pass, FocusCurrent leaves only the current ngon selected. Rebuilding the queue
        # from that selection would drop every other ngon, so keep the pass going instead.
        if self.HasCurrent():
            current = self.GetCurrentFace()
            if current and set(mc.ls(faces, long=True, flatten=True)) == {current}:
                self.FocusCurrent()
                return

        queue = []
        for face in faces:
            verts = GetFaceVertices(face)
            if len(verts) > 4:
                queue.append((face.split(".")[0], verts))

        if not queue:
            raise MeshCleanerException("No ngons are selected. Select ngon faces first (e.g. with Select > Ngons).")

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


class MeshCleanerWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.selector = MeshCleaner()
        self.fixer = NgonFixer()
        self.setWindowTitle("Mesh Cleaner")

        self.masterLayout = QVBoxLayout()
        self.setLayout(self.masterLayout)

        self.masterLayout.addWidget(QLabel("Select one or more meshes, then press the button."))

        # each entry: (dropdown text, selector method, label used in the result message)
        self.selectionOptions = [
            ("Ngons", self.selector.SelectNgons, "ngon"),
            ("Triangles", self.selector.SelectTriangles, "triangle"),
            ("Quads", self.selector.SelectQuads, "quad"),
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

        # --- fixing (acts on the type chosen in the dropdown) ---
        self.fixHintLabel = QLabel("")
        self.masterLayout.addWidget(self.fixHintLabel)

        self.startFixBtn = QPushButton("Fix Selected")
        self.startFixBtn.clicked.connect(self.StartFixBtnClicked)
        self.masterLayout.addWidget(self.startFixBtn)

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

        # --- polygon reduction (use after fixing) ---
        self.masterLayout.addWidget(QLabel("Reduce the polygon count of the selected meshes or faces:"))

        reduceRow = QHBoxLayout()
        self.reduceSlider = QSlider(Qt.Horizontal)
        self.reduceSlider.setRange(1, 95)  # 100% would remove the whole mesh
        self.reduceSlider.setValue(50)
        self.reduceSlider.valueChanged.connect(self.ReduceSliderChanged)
        reduceRow.addWidget(self.reduceSlider)
        self.reduceValueLabel = QLabel("")
        self.reduceValueLabel.setMinimumWidth(40)
        reduceRow.addWidget(self.reduceValueLabel)
        self.masterLayout.addLayout(reduceRow)

        reduceBtn = QPushButton("Reduce Polygons")
        reduceBtn.clicked.connect(self.ReduceBtnClicked)
        self.masterLayout.addWidget(reduceBtn)

        self.reduceStatusLabel = QLabel("")
        self.masterLayout.addWidget(self.reduceStatusLabel)
        self.ReduceSliderChanged(self.reduceSlider.value())

        self.faceTypeCombo.currentIndexChanged.connect(self.UpdateFixHint)
        self.UpdateFixHint()
        self.UpdateFixUI()

    def IsNonManifoldMode(self):
        return self.selectionOptions[self.faceTypeCombo.currentIndex()][1] == self.selector.SelectNonManifold

    def IsNgonMode(self):
        return self.selectionOptions[self.faceTypeCombo.currentIndex()][1] == self.selector.SelectNgons

    def UpdateFixHint(self):
        if self.IsNonManifoldMode():
            self.fixHintLabel.setText("Fix non-manifold geometry on the selected meshes:")
        elif self.IsNgonMode():
            self.fixHintLabel.setText("Fix the selected ngons one at a time:")
        else:
            self.fixHintLabel.setText(f"{self.faceTypeCombo.currentText()} have no fix option.")
        self.startFixBtn.setEnabled(self.IsNgonMode() or self.IsNonManifoldMode())

    def SelectBtnClicked(self):
        _, selectFn, label = self.selectionOptions[self.faceTypeCombo.currentIndex()]
        try:
            count = selectFn()
        except MeshCleanerException as e:
            QMessageBox.critical(self, "Error", f"{e}")
            return

        if count:
            self.resultLabel.setText(f"Selected {count} {label}(s).")
        else:
            self.resultLabel.setText(f"No {label}s found.")

    def StartFixBtnClicked(self):
        if self.IsNonManifoldMode():
            self.FixNonManifold()
            return

        try:
            self.fixer.Start()
        except MeshCleanerException as e:
            QMessageBox.critical(self, "Error", f"{e}")
            return
        self.UpdateFixUI()

    def FixNonManifold(self):
        # stop any ngon pass in progress so its Fix/Skip buttons don't act on stale faces
        self.fixer.queue = []
        self.fixer.index = 0
        self.UpdateFixUI()

        try:
            before, after = self.selector.FixNonManifold()
        except MeshCleanerException as e:
            QMessageBox.critical(self, "Error", f"{e}")
            return

        if not before:
            self.fixStatusLabel.setText("No non-manifold geometry found.")
        elif after:
            self.fixStatusLabel.setText(f"Fixed {before - after} of {before} non-manifold component(s); "
                                        f"{after} could not be fixed automatically.")
        else:
            self.fixStatusLabel.setText(f"Fixed all {before} non-manifold component(s).")

    def ReduceSliderChanged(self, value):
        self.reduceValueLabel.setText(f"{value}%")

    def ReduceBtnClicked(self):
        try:
            before, after, selectedFaces = self.selector.ReducePolygons(self.reduceSlider.value())
        except MeshCleanerException as e:
            QMessageBox.critical(self, "Error", f"{e}")
            return
        if selectedFaces:
            self.reduceStatusLabel.setText(f"Reduced {selectedFaces} selected face(s): "
                                           f"mesh total went from {before} to {after} faces.")
        else:
            self.reduceStatusLabel.setText(f"Reduced from {before} to {after} faces.")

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


MeshCleanerWidget().show()
