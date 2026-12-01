import importlib
import mayaRiggingTools.core.mayaUtilities
importlib.reload(mayaRiggingTools.core.mayaUtilities)

from mayaRiggingTools.core.mayaWidget import QMayaWidget
from mayaRiggingTools.core.mayaUtilities import (GetParent,
                                                 CreateFKCircleControllerForJNT,
                                                 CreateIKBoxControllerForJNT,
                                                 CreatePlus,
                                                 GetPosAsMVec,
                                                 PrintVec,
                                                 SetPosToMVec,
                                                 SetControllerThickness,
                                                 SetControllerColor)
from PySide6.QtWidgets import (QHBoxLayout, QVBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox,
                               QDoubleSpinBox, QSlider, QComboBox, QColorDialog)
from PySide6.QtGui import QRegularExpressionValidator, QColor
from PySide6.QtCore import Qt

import maya.cmds as mc
from maya.OpenMaya import MVector

class LimbRiggerException(Exception):
    pass

# preset controller colors, (r, g, b) from 0 to 1
CONTROLLER_COLOR_PRESETS = {
    "Yellow": (1.0, 1.0, 0.0),
    "Red":    (1.0, 0.0, 0.0),
    "Blue":   (0.0, 0.3, 1.0),
    "Green":  (0.0, 1.0, 0.0),
    "Cyan":   (0.0, 1.0, 1.0),
    "Pink":   (1.0, 0.4, 0.8),
    "Orange": (1.0, 0.5, 0.0),
    "Purple": (0.6, 0.2, 1.0),
    "White":  (1.0, 1.0, 1.0),
}
CUSTOM_COLOR_LABEL = "Custom..."

class LimbRigger:
    def __init__(self):
        self.nameBase = None
        self.rootJNT = None
        self.midJNT = None
        self.endJNT = None
        self.controllerSize = 10
        self.controllerThickness = 2
        self.controllerColor = CONTROLLER_COLOR_PRESETS["Yellow"]

    def CollectSelectionAsJNTs(self):
        selection = mc.ls(sl=True)
        if not selection or len(selection) != 3:
            raise LimbRiggerException(f"{selection} is the wrong selection, please select the root, middle, and end joint of the limb")
        
        for selected in selection:
            if mc.objectType(selected) != "joint":
                raise LimbRiggerException(f"{selected} is not a joint, please select the root, middle, and end joint of the limb")

        if GetParent(selection[2]) != selection[1] or GetParent(selection[1]) != selection[0]:
            raise LimbRiggerException(f"selected joints are not a limb chain: {selection}")

        self.rootJNT = selection[0]
        self.midJNT = selection[1]
        self.endJNT = selection[2]


    def RigLimb(self):
        endCTRL, endCTRLGRP = CreateFKCircleControllerForJNT(self.endJNT, self.controllerSize)
        midCTRL, midCTRLGRP = CreateFKCircleControllerForJNT(self.midJNT, self.controllerSize)
        rootCTRL, rootCTRLGRP = CreateFKCircleControllerForJNT(self.rootJNT, self.controllerSize)

        ## makes the fk work
        mc.parent(endCTRLGRP, midCTRL)
        mc.parent(midCTRLGRP, rootCTRL)

        ikEndCTRL, ikEndCTRLGRP = CreateIKBoxControllerForJNT(self.endJNT, self.controllerSize)

        ikHandleName = f"ikHandle_{self.nameBase}"
        mc.ikHandle(n=ikHandleName, sj=self.rootJNT, ee=self.endJNT, sol="ikRPsolver")

        rootJNTPOS = GetPosAsMVec(self.rootJNT)
        endJNTPOS = GetPosAsMVec(self.endJNT)
        poleVectorValues = mc.getAttr(f"{ikHandleName}.poleVector")[0]
        poleVector = MVector(poleVectorValues[0], poleVectorValues[1], poleVectorValues[2])
        poleVector.normalize()

        PrintVec(rootJNTPOS)
        PrintVec(endJNTPOS)
        PrintVec(poleVector)

        rootToEndVec: MVector = endJNTPOS - rootJNTPOS
        limbLength = rootToEndVec.length()

        poleVectorCTRLPOS = rootJNTPOS + rootToEndVec/2.0 + poleVector * limbLength

        ikMidCTRL = f"AC_IK_{self.midJNT}"
        mc.spaceLocator(n=ikMidCTRL)

        ikMidCTRLGRP = f"{ikMidCTRL}_GRP"
        mc.group(ikMidCTRL, n=ikMidCTRLGRP)

        SetPosToMVec(ikMidCTRLGRP, poleVectorCTRLPOS)
        mc.poleVectorConstraint(ikMidCTRL, ikHandleName)

        mc.parent(ikHandleName, ikEndCTRL)

        ikfkBlendCTRL = CreatePlus(self.nameBase + "_ikfk_blend", 1)
        ikfkBlendCTRLGRP = f"{ikfkBlendCTRL}_GRP"
        mc.group(ikfkBlendCTRL, n=ikfkBlendCTRLGRP)
        ikfkBlendPOS = rootJNTPOS + MVector(rootJNTPOS.x, 0, 0)
        SetPosToMVec(ikfkBlendCTRL, ikfkBlendPOS)

        ikfkBlendAttrName = "ikfk_Blend"
        mc.addAttr(ikfkBlendCTRL, ln=ikfkBlendAttrName, k=True, min=0, max=1, at="double")
        ikfkBlendAttr = f"{ikfkBlendCTRL}.{ikfkBlendAttrName}"

        mc.setAttr(f"{ikfkBlendCTRL}.tx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCTRL}.ty", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCTRL}.tz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCTRL}.sx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCTRL}.sy", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCTRL}.sz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCTRL}.rx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCTRL}.ry", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCTRL}.rz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCTRL}.v", lock=True, channelBox=False, k=False)

        endOrientConstraint = mc.orientConstraint(ikEndCTRL, self.endJNT)[0]

        mc.expression(s=f"{ikHandleName}.ikBlend={ikfkBlendAttr};")
        mc.expression(s=f"{ikEndCTRLGRP}.v={ikfkBlendAttr};")
        mc.expression(s=f"{ikMidCTRLGRP}.v={ikfkBlendAttr};")

        for ctrl in [rootCTRL, midCTRL, endCTRL, ikEndCTRL, ikMidCTRL, ikfkBlendCTRL]:
            SetControllerThickness(ctrl, self.controllerThickness)
            SetControllerColor(ctrl, self.controllerColor)

        # finish the rest of the rig:
        # 1st, control the fk visibility with expression, you only need one line to do this
        # 2nd, control the ikfk blend for the wrist rotation with expression, should be 2 lines, each controls one of the weight on the orient constraint
        # 3rd, group everything into a group with the name self.nameBase + "_Rig_GRP"

class limbRiggerWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Limb Rigger")

        self.rigger = LimbRigger()

        masterLayout = QVBoxLayout()
        self.setLayout(masterLayout)

        masterLayout.addWidget(QLabel("Please select the root, middle, and end joint of the limb:"))

        jntInfoLayout = QHBoxLayout()
        masterLayout.addLayout(jntInfoLayout)
        jntInfoLayout.addWidget(QLabel("Joints:"))
        self.jntSelectionLineEdit = QLineEdit()
        self.jntSelectionLineEdit.setReadOnly(True)
        jntInfoLayout.addWidget(self.jntSelectionLineEdit)
        collectJointNameBTN = QPushButton("<<<")
        collectJointNameBTN.clicked.connect(self.CollectJNTNameBTNClicked)
        jntInfoLayout.addWidget(collectJointNameBTN)

        rigInfoLayout = QHBoxLayout()
        masterLayout.addLayout(rigInfoLayout)
        rigInfoLayout.addWidget(QLabel("Name base:"))
        self.nameBaseLineEdit = QLineEdit()
        self.nameBaseLineEdit.setValidator(QRegularExpressionValidator("[a-zA-Z_]+[0-9]*"))
        rigInfoLayout.addWidget(self.nameBaseLineEdit)

        ctrlSizeLayout = QHBoxLayout()
        masterLayout.addLayout(ctrlSizeLayout)
        ctrlSizeLayout.addWidget(QLabel("Controller size:"))
        self.ctrlSizeSpinBox = QDoubleSpinBox()
        self.ctrlSizeSpinBox.setRange(0.1, 1000)
        self.ctrlSizeSpinBox.setSingleStep(1)
        self.ctrlSizeSpinBox.setValue(self.rigger.controllerSize)
        ctrlSizeLayout.addWidget(self.ctrlSizeSpinBox)

        # thickness: slider + label showing the value
        thicknessLayout = QHBoxLayout()
        masterLayout.addLayout(thicknessLayout)
        thicknessLayout.addWidget(QLabel("Thickness:"))
        self.thicknessSlider = QSlider(Qt.Orientation.Horizontal)
        self.thicknessSlider.setRange(1, 10)
        self.thicknessSlider.setValue(self.rigger.controllerThickness)
        self.thicknessSlider.valueChanged.connect(self.ThicknessSliderChanged)
        thicknessLayout.addWidget(self.thicknessSlider)
        self.thicknessValueLabel = QLabel(str(self.rigger.controllerThickness))
        self.thicknessValueLabel.setMinimumWidth(20)
        thicknessLayout.addWidget(self.thicknessValueLabel)

        # color: preset dropdown (last item opens the color editor) + swatch
        colorLayout = QHBoxLayout()
        masterLayout.addLayout(colorLayout)
        colorLayout.addWidget(QLabel("Color:"))
        self.colorComboBox = QComboBox()
        for name, rgb in CONTROLLER_COLOR_PRESETS.items():
            self.colorComboBox.addItem(name, rgb)
        self.colorComboBox.addItem(CUSTOM_COLOR_LABEL)
        self.colorComboBox.activated.connect(self.ColorComboBoxActivated)
        colorLayout.addWidget(self.colorComboBox)
        self.colorSwatch = QPushButton()
        self.colorSwatch.setFixedWidth(40)
        self.colorSwatch.setToolTip("Pick a custom color")
        self.colorSwatch.clicked.connect(self.PickCustomColor)
        colorLayout.addWidget(self.colorSwatch)
        self.UpdateColorSwatch()

        rigBTN = QPushButton("Rig Limb")
        rigBTN.clicked.connect(self.RigBTNClicked)
        masterLayout.addWidget(rigBTN)

    def RigBTNClicked(self):
        try:
            self.rigger.nameBase = self.nameBaseLineEdit.text()
            self.rigger.controllerSize = self.ctrlSizeSpinBox.value()
            self.rigger.RigLimb()
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to rig the limb", f"{e}")

    def ThicknessSliderChanged(self, value):
        self.rigger.controllerThickness = value
        self.thicknessValueLabel.setText(str(value))

    def ColorComboBoxActivated(self, index):
        rgb = self.colorComboBox.itemData(index)
        if rgb is None: # the "Custom..." item has no preset color
            self.PickCustomColor()
            return

        self.rigger.controllerColor = tuple(rgb)
        self.UpdateColorSwatch()

    def PickCustomColor(self):
        currentColor = QColor.fromRgbF(*self.rigger.controllerColor)
        pickedColor = QColorDialog.getColor(currentColor, self, "Pick Controller Color")
        if pickedColor.isValid(): # invalid means the user cancelled the dialog
            self.rigger.controllerColor = (pickedColor.redF(), pickedColor.greenF(), pickedColor.blueF())
            self.colorComboBox.setCurrentText(CUSTOM_COLOR_LABEL)
        else:
            self.SyncComboBoxToColor()
        self.UpdateColorSwatch()

    def SyncComboBoxToColor(self):
        # after cancelling, show the preset that matches the current color, or "Custom..."
        for i in range(self.colorComboBox.count()):
            rgb = self.colorComboBox.itemData(i)
            if rgb is not None and tuple(rgb) == tuple(self.rigger.controllerColor):
                self.colorComboBox.setCurrentIndex(i)
                return
        self.colorComboBox.setCurrentText(CUSTOM_COLOR_LABEL)

    def UpdateColorSwatch(self):
        self.colorSwatch.setStyleSheet(f"background-color: {QColor.fromRgbF(*self.rigger.controllerColor).name()};")


    def CollectJNTNameBTNClicked(self):
        try:
            self.rigger.CollectSelectionAsJNTs()
            self.jntSelectionLineEdit.setText(f"{self.rigger.rootJNT},{self.rigger.midJNT},{self.rigger.endJNT}")
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to collect Joints, f{e}")


    def GetWidgetHash(self):
        return "28f8579d1232191a92e9390a9088d4e9f48d5db75c8dab7c5314fae20ca47ef6"

limbRiggerWidget().show()