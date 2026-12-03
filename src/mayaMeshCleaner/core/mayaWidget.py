import maya.cmds as mc
from PySide6.QtWidgets import QMainWindow, QWidget
from PySide6.QtCore import Qt

import maya.OpenMayaUI as omui
from shiboken6 import wrapInstance

def GetMayaMainWindow()->QMainWindow:
        mayaMainWindow = omui.MQtUtil.mainWindow()
        return wrapInstance(int(mayaMainWindow), QMainWindow)   ## mayaMainWindow is a low C++ object, we convert it to an into to get its address, and then convert to python QMainWindow

def RemoveWidgetWithHash(hashname):
     for widget in GetMayaMainWindow().findChildren(QWidget, hashname):
         widget.deleteLater()

class QMayaWidget(QWidget): ## creates a class called QMayaWidget that is based on QWidget
    def __init__(self):
        super().__init__(parent = GetMayaMainWindow())
        RemoveWidgetWithHash(self.GetWidgetHash())  ## remove any existing widget that has the hash name

        self.setObjectName(self.GetWidgetHash())    ## give every new instance of this widget the same widget has as their name
        self.setWindowFlags(Qt.WindowType.Window)

    def GetWidgetHash(self):        ## a hash is a globally unique ID
         return "38f8579d1232191a92e9390a9088d4e9f48d5db75c8dab7c5314fae20ca47ef6"

testWidget = QMainWindow()
print(GetMayaMainWindow())
testWidget.show()