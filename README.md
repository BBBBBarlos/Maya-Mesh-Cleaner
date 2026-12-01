# Maya Mesh Cleaner
A Maya tool for finding and fixing problem geometry: select ngons, triangles, quads, or non-manifold geometry, fix ngons and non-manifold geometry, and reduce the polygon count.

<img src="./Assets/screenCaptures/MeshCleanerWindow.png" alt="Mesh Cleaner window">

## Tech Stack
|NAME  |VERSION|
|------|-------|
|Maya  |2025+  |
|python|3.12   |
|pyside|6      |

## How to Install
1. Download and unzip the folder to your desktop.
2. Find the file named `Install.mel`.
3. Drag the file into the Maya viewport.
4. A **Mesh Cleaner** button will appear on the current shelf.

## How to Use Mesh Cleaner

### Select problem geometry
1. Select one or more meshes (whole objects or any of their components).
2. Choose what to find from the dropdown:
   - **Ngons**: faces with more than 4 sides
   - **Triangles**: 3-sided faces
   - **Quads**: 4-sided faces
   - **Non-Manifold Geometry**: vertices and edges that make the mesh non-manifold
3. Click **Select**. The matching components are selected and the count is shown below the button.

### Fix selected geometry
**Fix Selected** fixes whatever type is chosen in the dropdown:
- **Ngons**: select ngon faces first (step 3 above), then click **Fix Selected**. The tool frames each ngon one at a time. Click **Fix** to rebuild it as quads/triangles, or **Skip** to leave it and fix it by hand. A summary of fixed and skipped ngons is shown at the end.
- **Non-Manifold Geometry**: runs Maya's Mesh > Cleanup non-manifold fix on the selected meshes and reports how many components were fixed. Anything it couldn't fix automatically is counted so you can fix it by hand.
- **Triangles** and **Quads** have no fix, so the button is disabled.

Each fix can be undone with **Ctrl+Z**.

### Reduce polygon count
1. Fix any non-manifold geometry first. Reduction will not run on meshes that still have it.
2. Select one or more meshes.
3. Drag the slider to choose how much to reduce (1–95%).
4. Click **Reduce Polygons**. The face count before and after is shown below the button.

Reduction tries to keep quads, open borders, and hard edges, and can be undone with a single **Ctrl+Z**.
