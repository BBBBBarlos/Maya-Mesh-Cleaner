import importlib
import mayaRiggingTools.core.mayaUtilities
importlib.reload(mayaRiggingTools.core.mayaUtilities)

from mayaRiggingTools.core.mayaWidget import QMayaWidget
from mayaRiggingTools.core.mayaUtilities import CreatePlus, GetPosAsMVec, SetPosToMVec
from PySide6.QtWidgets import (QHBoxLayout, QVBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox,
                               QDoubleSpinBox, QComboBox, QCheckBox)
from PySide6.QtGui import QRegularExpressionValidator

import maya.cmds as mc
from maya.OpenMaya import MVector

class HandRiggerException(Exception):
    pass

FINGER_LABELS = ["thumb", "index", "middle", "ring", "pinky"]

# words to look for in joint names to figure out which finger is which
FINGER_KEYWORDS = {
    "thumb":  ["thumb"],
    "index":  ["index", "pointer"],
    "middle": ["middle"],
    "ring":   ["ring"],
    "pinky":  ["pinky", "pinkie", "little"],
}

# how much each attribute unit rotates the finger joints, in degrees
# (bend/curl/pose: 10 = 90 degrees, spread: 10 = 30 degrees on the outer fingers)
BEND_DEGREES_PER_UNIT = 9
SPREAD_DEGREES_PER_UNIT = 3

# how strongly "curl" affects each finger
CURL_WEIGHTS = {"thumb": 0.5}

# predefined poses: bend amount per finger (-10 to 10) and spread amount.
# "other" is used for fingers that could not be identified as thumb/index/middle/ring/pinky.
POSES = {
    "Fist":     {"thumb": 5, "index": 10, "middle": 10, "ring": 10, "pinky": 10, "other": 10, "spread": 0},
    "Victory":  {"thumb": 6, "index": 0,  "middle": 0,  "ring": 10, "pinky": 10, "other": 10, "spread": 5},
    "Point":    {"thumb": 6, "index": 0,  "middle": 10, "ring": 10, "pinky": 10, "other": 10, "spread": 0},
    "ThumbsUp": {"thumb": 0, "index": 10, "middle": 10, "ring": 10, "pinky": 10, "other": 10, "spread": 0},
    "Rock":     {"thumb": 6, "index": 0,  "middle": 10, "ring": 10, "pinky": 0,  "other": 10, "spread": 3},
    "Relaxed":  {"thumb": 1, "index": 1,  "middle": 2,  "ring": 3,  "pinky": 4,  "other": 2,  "spread": 1},
}
POSE_NAMES = ["None"] + list(POSES.keys()) # enum index 0 means no pose

class Finger:
    def __init__(self, joints):
        self.joints = joints  # the whole chain, base to tip
        self.label = None     # thumb, index, middle, ring, pinky or a generated name
        self.spreadFactor = 0 # -1 to 1, how far this finger fans out when spreading

    def GetControlledJoints(self):
        # the last joint of a chain is just the tip and doesn't need a controller
        return self.joints[:-1] if len(self.joints) > 1 else self.joints

    def GetPoseKey(self):
        return self.label if self.label in FINGER_LABELS else "other"

class HandRigger:
    def __init__(self):
        self.nameBase = None
        self.wristJNT = None
        self.fingers = []
        self.controllerSize = 2
        self.bendAxis = "Z"
        self.spreadAxis = "Y"
        # 1 or -1: which way positive values rotate the joints (mirrored hands usually need the opposite)
        self.bendDirection = -1
        self.spreadDirection = -1

    def CollectSelectionAsWrist(self):
        selection = mc.ls(sl=True)
        if not selection or len(selection) != 1:
            raise HandRiggerException(f"{selection} is the wrong selection, please select only the wrist joint")

        wrist = selection[0]
        if mc.objectType(wrist) != "joint":
            raise HandRiggerException(f"{wrist} is not a joint, please select the wrist joint")

        fingerBases = mc.listRelatives(wrist, c=True, type="joint")
        if not fingerBases:
            raise HandRiggerException(f"{wrist} has no child joints, please select a wrist joint with fingers under it")

        self.wristJNT = wrist
        self.fingers = [Finger(self.GetJointChain(base)) for base in fingerBases]
        self.LabelFingers()
        self.SetSpreadFactors()

    def GetJointChain(self, baseJNT):
        chain = [baseJNT]
        while True:
            children = mc.listRelatives(chain[-1], c=True, type="joint")
            if not children:
                return chain
            chain.append(children[0])

    def LabelFingers(self):
        # 1st try: find the finger name in the joint name
        for finger in self.fingers:
            jointName = finger.joints[0].lower()
            for label, keywords in FINGER_KEYWORDS.items():
                if any(keyword in jointName for keyword in keywords) and label not in [f.label for f in self.fingers]:
                    finger.label = label
                    break

        unlabeled = [f for f in self.fingers if f.label is None]
        if not unlabeled:
            return

        # 2nd try: if we know the thumb and there are 4 other fingers, the one closest to the thumb is the index
        thumb = self.GetFingerByLabel("thumb")
        others = [f for f in self.fingers if f is not thumb]
        if thumb and len(others) == 4:
            thumbPos = GetPosAsMVec(thumb.joints[0])
            others.sort(key=lambda f: (GetPosAsMVec(f.joints[0]) - thumbPos).length())
            for finger, label in zip(others, ["index", "middle", "ring", "pinky"]):
                finger.label = label
            return

        # otherwise give them generic names
        for i, finger in enumerate(unlabeled):
            finger.label = f"finger{i + 1:02d}"

    def GetFingerByLabel(self, label):
        for finger in self.fingers:
            if finger.label == label:
                return finger
        return None

    def SetSpreadFactors(self):
        # order the fingers across the hand, then fan them out from the middle: -1 on one side, 1 on the other
        thumb = self.GetFingerByLabel("thumb")
        others = [f for f in self.fingers if f is not thumb]
        others.sort(key=lambda f: FINGER_LABELS.index(f.label) if f.label in FINGER_LABELS else len(FINGER_LABELS))

        count = len(others)
        for i, finger in enumerate(others):
            finger.spreadFactor = (i - (count - 1) / 2.0) / ((count - 1) / 2.0) if count > 1 else 0

        if thumb:
            thumb.spreadFactor = -1 # the thumb sits on the index side

    def RigHand(self):
        if not self.wristJNT:
            raise HandRiggerException("please select the wrist joint first")
        if not self.nameBase:
            raise HandRiggerException("please give the rig a name base")

        mc.undoInfo(openChunk=True)
        try:
            self.BuildRig()
        finally:
            mc.undoInfo(closeChunk=True)

    def BuildRig(self):
        rigGRP = mc.group(em=True, n=f"{self.nameBase}_Rig_GRP")

        # all finger controllers live under a group that follows the wrist
        fingersGRP = mc.group(em=True, n=f"{self.nameBase}_fingers_GRP")
        mc.matchTransform(fingersGRP, self.wristJNT)
        mc.parentConstraint(self.wristJNT, fingersGRP, mo=True)
        mc.parent(fingersGRP, rigGRP)

        handCTRL, handCTRLGRP = self.CreateHandController()
        mc.parent(handCTRLGRP, rigGRP)

        expressionLines = []
        for finger in self.fingers:
            parent = fingersGRP
            for i, jnt in enumerate(finger.GetControlledJoints()):
                ctrl, ctrlGRP, ctrlDRV = self.CreateFingerController(jnt)
                mc.parent(ctrlGRP, parent)
                parent = ctrl

                expressionLines.append(self.GetBendExpression(finger, ctrlDRV, handCTRL))
                if i == 0: # spread only rotates the base knuckle
                    expressionLines.append(self.GetSpreadExpression(finger, ctrlDRV, handCTRL))

        mc.expression(s="\n".join(expressionLines), n=f"{self.nameBase}_hand_EXP")
        mc.select(handCTRL)

    def CreateFingerController(self, jnt):
        # AC_FK_<jnt>_GRP (offset, matches joint) > AC_FK_<jnt>_DRV (driven by the hand controls) > AC_FK_<jnt> (animator)
        ctrlName = f"AC_FK_{jnt}"
        ctrlGRP = mc.group(em=True, n=f"{ctrlName}_GRP")
        mc.matchTransform(ctrlGRP, jnt)
        ctrlDRV = mc.group(em=True, n=f"{ctrlName}_DRV", p=ctrlGRP)

        ctrl = mc.circle(n=ctrlName, r=self.controllerSize, nr=(1, 0, 0), ch=False)[0]
        ctrl = mc.parent(ctrl, ctrlDRV, r=True)[0]
        mc.orientConstraint(ctrl, jnt)

        return ctrl, ctrlGRP, ctrlDRV

    def CreateHandController(self):
        handCTRL = CreatePlus(f"AC_{self.nameBase}_hand", self.controllerSize * 0.5)
        handCTRLGRP = mc.group(handCTRL, n=f"{handCTRL}_GRP")

        # put it above the hand, as far as the longest finger reaches
        wristPos = GetPosAsMVec(self.wristJNT)
        handLength = max((GetPosAsMVec(f.joints[-1]) - wristPos).length() for f in self.fingers)
        SetPosToMVec(handCTRLGRP, wristPos + MVector(0, max(handLength, self.controllerSize * 3), 0))
        mc.parentConstraint(self.wristJNT, handCTRLGRP, mo=True)

        for attr in ["tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"]:
            mc.setAttr(f"{handCTRL}.{attr}", lock=True, channelBox=False, k=False)

        mc.addAttr(handCTRL, ln="curl", k=True, min=-10, max=10, at="double")
        mc.addAttr(handCTRL, ln="spread", k=True, min=-10, max=10, at="double")
        for finger in self.fingers:
            mc.addAttr(handCTRL, ln=f"{finger.label}_bend", k=True, min=-10, max=10, at="double")
        mc.addAttr(handCTRL, ln="pose", k=True, at="enum", en=":".join(POSE_NAMES))
        mc.addAttr(handCTRL, ln="poseWeight", k=True, min=0, max=10, dv=10, at="double")

        return handCTRL, handCTRLGRP

    def GetPoseTerm(self, handCTRL, valueKey):
        # sums to the selected pose's value, e.g. (hand.pose==1)*10 + (hand.pose==2)*0 ...
        terms = []
        for poseIndex, poseName in enumerate(POSE_NAMES):
            if poseName in POSES and POSES[poseName][valueKey] != 0:
                terms.append(f"({handCTRL}.pose=={poseIndex})*{POSES[poseName][valueKey]}")
        if not terms:
            return "0"
        return f"{handCTRL}.poseWeight/10.0*({' + '.join(terms)})"

    def GetBendExpression(self, finger, ctrlDRV, handCTRL):
        curlWeight = CURL_WEIGHTS.get(finger.label, 1)
        poseTerm = self.GetPoseTerm(handCTRL, finger.GetPoseKey())
        return (f"{ctrlDRV}.r{self.bendAxis.lower()} = ({handCTRL}.{finger.label}_bend"
                f" + {handCTRL}.curl*{curlWeight} + {poseTerm}) * {BEND_DEGREES_PER_UNIT * self.bendDirection};")

    def GetSpreadExpression(self, finger, ctrlDRV, handCTRL):
        poseTerm = self.GetPoseTerm(handCTRL, "spread")
        return (f"{ctrlDRV}.r{self.spreadAxis.lower()} = ({handCTRL}.spread + {poseTerm})"
                f" * {SPREAD_DEGREES_PER_UNIT * self.spreadDirection} * {finger.spreadFactor:.3f};")

class handRiggerWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hand Rigger")

        self.rigger = HandRigger()

        masterLayout = QVBoxLayout()
        self.setLayout(masterLayout)

        masterLayout.addWidget(QLabel("Please select the wrist joint:"))

        wristLayout = QHBoxLayout()
        masterLayout.addLayout(wristLayout)
        wristLayout.addWidget(QLabel("Wrist:"))
        self.wristLineEdit = QLineEdit()
        self.wristLineEdit.setReadOnly(True)
        wristLayout.addWidget(self.wristLineEdit)
        collectWristBTN = QPushButton("<<<")
        collectWristBTN.clicked.connect(self.CollectWristBTNClicked)
        wristLayout.addWidget(collectWristBTN)

        self.fingersLabel = QLabel("Fingers: -")
        self.fingersLabel.setWordWrap(True)
        masterLayout.addWidget(self.fingersLabel)

        nameLayout = QHBoxLayout()
        masterLayout.addLayout(nameLayout)
        nameLayout.addWidget(QLabel("Name base:"))
        self.nameBaseLineEdit = QLineEdit()
        self.nameBaseLineEdit.setValidator(QRegularExpressionValidator("[a-zA-Z_]+[0-9]*"))
        nameLayout.addWidget(self.nameBaseLineEdit)

        sizeLayout = QHBoxLayout()
        masterLayout.addLayout(sizeLayout)
        sizeLayout.addWidget(QLabel("Controller size:"))
        self.ctrlSizeSpinBox = QDoubleSpinBox()
        self.ctrlSizeSpinBox.setRange(0.1, 1000)
        self.ctrlSizeSpinBox.setSingleStep(0.5)
        self.ctrlSizeSpinBox.setValue(self.rigger.controllerSize)
        sizeLayout.addWidget(self.ctrlSizeSpinBox)

        # joint orientation differs between skeletons, so let the user pick the rotation axes
        axisLayout = QHBoxLayout()
        masterLayout.addLayout(axisLayout)
        axisLayout.addWidget(QLabel("Bend axis:"))
        self.bendAxisComboBox = QComboBox()
        self.bendAxisComboBox.addItems(["X", "Y", "Z"])
        self.bendAxisComboBox.setCurrentText(self.rigger.bendAxis)
        axisLayout.addWidget(self.bendAxisComboBox)
        axisLayout.addWidget(QLabel("Spread axis:"))
        self.spreadAxisComboBox = QComboBox()
        self.spreadAxisComboBox.addItems(["X", "Y", "Z"])
        self.spreadAxisComboBox.setCurrentText(self.rigger.spreadAxis)
        axisLayout.addWidget(self.spreadAxisComboBox)

        # flip these if the fingers bend or spread the wrong way (e.g. on the mirrored hand)
        reverseLayout = QHBoxLayout()
        masterLayout.addLayout(reverseLayout)
        self.reverseBendCheckBox = QCheckBox("Reverse bend")
        reverseLayout.addWidget(self.reverseBendCheckBox)
        self.reverseSpreadCheckBox = QCheckBox("Reverse spread")
        reverseLayout.addWidget(self.reverseSpreadCheckBox)

        rigBTN = QPushButton("Rig Hand")
        rigBTN.clicked.connect(self.RigBTNClicked)
        masterLayout.addWidget(rigBTN)

    def CollectWristBTNClicked(self):
        try:
            self.rigger.CollectSelectionAsWrist()
            self.wristLineEdit.setText(self.rigger.wristJNT)
            fingerInfo = ", ".join(f"{f.label} ({f.joints[0]})" for f in self.rigger.fingers)
            self.fingersLabel.setText(f"Fingers: {fingerInfo}")
        except HandRiggerException as e:
            QMessageBox.critical(self, "Failed to collect the wrist joint", f"{e}")

    def RigBTNClicked(self):
        try:
            self.rigger.nameBase = self.nameBaseLineEdit.text()
            self.rigger.controllerSize = self.ctrlSizeSpinBox.value()
            self.rigger.bendAxis = self.bendAxisComboBox.currentText()
            self.rigger.spreadAxis = self.spreadAxisComboBox.currentText()
            self.rigger.bendDirection = 1 if self.reverseBendCheckBox.isChecked() else -1
            self.rigger.spreadDirection = 1 if self.reverseSpreadCheckBox.isChecked() else -1
            if self.rigger.bendAxis == self.rigger.spreadAxis:
                raise HandRiggerException("bend axis and spread axis must be different")
            self.rigger.RigHand()
        except HandRiggerException as e:
            QMessageBox.critical(self, "Failed to rig the hand", f"{e}")

    def GetWidgetHash(self):
        return "d41c7a0e5b9f3a62c8e1f47b2d90a5c3e6f18b74a2c95d03e7b61f8a4c2d9e50"

handRiggerWidget().show()
