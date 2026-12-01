import maya.cmds as mc
import maya.mel as mel
from maya.OpenMaya import MVector

def GetParent(ObjectToGetParent):
    parent = mc.listRelatives(ObjectToGetParent, p=True)
    if not parent or len(parent) == 0:
        return None

    return parent[0]

def CreateFKCircleControllerForJNT(JNT, size=10):
    ctrlName = "AC_FK_" + JNT
    mc.circle(n=ctrlName, r=size, nr=(1,0,0))

    ctrlGRP = ctrlName + "_GRP"
    mc.group(n=ctrlGRP)
    mc.matchTransform(ctrlGRP, JNT)
    mc.orientConstraint(ctrlName, JNT)

    return ctrlName, ctrlGRP

def CreateIKBoxControllerForJNT(JNT, size=10):
    boxName = "AC_IK_" + JNT
    boxName = CreateBox(boxName, size)
    boxGRPName = boxName + "_GRP"
    mc.group(boxName, n=boxGRPName)
    mc.matchTransform(boxGRPName, JNT)

    return boxName, boxGRPName

def CreateBox(name, size):
    mel.eval(f"curve -n {name} -d 1 -p -0.5 0.5 0.5 -p 0.5 0.5 0.5 -p 0.5 0.5 -0.5 -p -0.5 0.5 -0.5 -p -0.5 0.5 0.5 -p -0.5 -0.5 0.5 -p 0.5 -0.5 0.5 -p 0.5 0.5 0.5 -p 0.5 -0.5 0.5 -p 0.5 -0.5 -0.5 -p 0.5 0.5 -0.5 -p 0.5 -0.5 -0.5 -p -0.5 -0.5 -0.5 -p -0.5 0.5 -0.5 -p -0.5 -0.5 -0.5 -p -0.5 -0.5 0.5 -k 0 -k 1 -k 2 -k 3 -k 4 -k 5 -k 6 -k 7 -k 8 -k 9 -k 10 -k 11 -k 12 -k 13 -k 14 -k 15;")
    mc.setAttr(f"{name}.scale", size, size, size, type="double3")

    mc.makeIdentity(name, apply=True)
    return name


def CreatePlus(name, size):
    mel.eval(f"curve -n {name} -d 1 -p -3 1 0 -p -1 1 0 -p -1 3 0 -p 1 3 0 -p 1 1 0 -p 3 1 0 -p 3 -1 0 -p 1 -1 0 -p 1 -3 0 -p -1 -3 0 -p -1 -1 0 -p -3 -1 0 -p -3 1 0 -k 0 -k 1 -k 2 -k 3 -k 4 -k 5 -k 6 -k 7 -k 8 -k 9 -k 10 -k 11 -k 12;")
    mc.setAttr(f"{name}.scale", size, size, size, type="double3")

    mc.makeIdentity(name, apply=True)
    return name

def SetControllerThickness(ctrl, thickness):
    # lineWidth lives on the nurbsCurve shape, not the transform
    for shape in mc.listRelatives(ctrl, s=True, f=True) or []:
        if mc.attributeQuery("lineWidth", node=shape, exists=True):
            mc.setAttr(f"{shape}.lineWidth", thickness)

def SetControllerColor(ctrl, color):
    # color is an (r, g, b) tuple with values from 0 to 1
    for shape in mc.listRelatives(ctrl, s=True, f=True) or []:
        mc.setAttr(f"{shape}.overrideEnabled", 1)
        mc.setAttr(f"{shape}.overrideRGBColors", 1)
        mc.setAttr(f"{shape}.overrideColorRGB", color[0], color[1], color[2], type="double3")

def GetPosAsMVec(object)->MVector:
    #  q means we are querying, t means we query translate, ws means world space
    positions = mc.xform(object, q=True, t=True, ws=True)
    return MVector(positions[0], positions[1], positions[2])

def PrintVec(vec: MVector):
    print(f"<{vec.x}, {vec.y}, {vec.z}>")

def SetPosToMVec(object, vec: MVector):
    mc.xform(object, t=(vec.x, vec.y, vec.z), ws=True)