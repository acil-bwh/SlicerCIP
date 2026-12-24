import os
import shutil
import tempfile
import unittest

import numpy as np
import slicer
import vtk
from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy


class ParticlesDisplayTest(unittest.TestCase):
    """ Test of the display and the reader of particles with synthetic data """

    # LPS coordinates of the particles, as in the files of CIP
    POINTS = np.array([[10., 20., 30.], [40., -20., 5.], [-60., 5., -15.]])
    SCALE = np.array([2., 3., 4.])
    # The three vectors are different and none of them is parallel to an axis
    VECTORS = {"hevec0": [0.6, 0.8, 0.], "hevec1": [0., 0.6, 0.8], "hevec2": [0.8, 0., 0.6]}

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.folder = tempfile.mkdtemp()

    def tearDown(self):
        slicer.mrmlScene.Clear(0)
        shutil.rmtree(self.folder, ignore_errors=True)

    # ------------------------------------------------------------------ Helpers
    def createFile(self, name="particles.vtk"):
        polyData = vtk.vtkPolyData()
        points = vtk.vtkPoints()
        points.SetData(numpy_to_vtk(self.POINTS, deep=True))
        polyData.SetPoints(points)
        cells = vtk.vtkCellArray()
        for i in range(len(self.POINTS)):
            cells.InsertNextCell(1, [i])
        polyData.SetVerts(cells)
        arrays = [("scale", self.SCALE), ("h0", np.array([-100., -200., -300.]))]
        arrays += [(vectorName, np.tile(vector, (len(self.POINTS), 1))) for vectorName, vector in self.VECTORS.items()]
        for arrayName, values in arrays:
            array = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
            array.SetName(arrayName)
            polyData.GetPointData().AddArray(array)
        labels = vtk.vtkStringArray()
        labels.SetName("labels")
        for i in range(len(self.POINTS)):
            labels.InsertNextValue("p%d" % i)
        polyData.GetPointData().AddArray(labels)
        writer = vtk.vtkXMLPolyDataWriter() if name.endswith(".vtp") else vtk.vtkPolyDataWriter()
        writer.SetInputData(polyData)
        writer.SetFileName(os.path.join(self.folder, name))
        writer.Write()
        return writer.GetFileName()

    def loadParticles(self, **kwargs):
        node = slicer.util.loadNodeFromFile(self.createFile(**kwargs), "ParticlesFile")
        self.assertTrue(node.IsA("vtkMRMLParticlesNode"))
        return node

    def glyphs(self, node):
        """ Points of the glyphs that the 3D view gets, in one array for each particle """
        connection = node.GetDisplayNode().GetOutputMeshConnection()
        connection.GetProducer().Update()
        points = vtk_to_numpy(connection.GetProducer().GetOutputDataObject(connection.GetIndex()).GetPoints().GetData())
        return points.reshape(len(self.POINTS), -1, 3)

    def assertCylinders(self, node, vectorName, radius, height):
        """ Check the center, the axis, the radius and the height of the cylinders """
        axis = np.array(self.VECTORS[vectorName]) * [-1, -1, 1]  # LPS to RAS
        for i, points in enumerate(self.glyphs(node)):
            relative = points - self.POINTS[i] * [-1, -1, 1]
            alongAxis = relative.dot(axis)
            fromAxis = np.linalg.norm(relative - np.outer(alongAxis, axis), axis=1)
            np.testing.assert_allclose(np.abs(alongAxis), height / 2., atol=1e-3)
            np.testing.assert_allclose(fromAxis, radius * self.SCALE[i], atol=1e-3)

    # ------------------------------------------------------------------ Tests
    def test_displayPipeline(self):
        node = self.loadParticles()
        displayNode = node.GetDisplayNode()
        self.assertTrue(displayNode.IsA("vtkMRMLParticlesDisplayNode"))
        self.assertEqual(displayNode.GetParticlesColorBy(), "scale")
        self.assertEqual(displayNode.GetScalarRange(), (2., 4.))
        self.assertCylinders(node, "hevec2", 1., 0.4)

        # Every property changes the glyphs and notifies the change once
        events = []
        displayNode.AddObserver(vtk.vtkCommand.ModifiedEvent, lambda caller, event: events.append(event))
        displayNode.SetParticlesType(displayNode.ParticlesTypeVessel)
        self.assertCylinders(node, "hevec0", 1., 0.4)
        displayNode.SetParticlesType(displayNode.ParticlesTypeFissure)
        self.assertCylinders(node, "hevec1", 1., 0.4)
        displayNode.SetScaleFactor(0.5)
        self.assertCylinders(node, "hevec1", 0.5, 0.2)
        displayNode.SetParticleSize(3.)
        self.assertCylinders(node, "hevec1", 0.5, 1.5)
        displayNode.SetParticleSize(3.)
        self.assertEqual(len(events), 4)
        numberOfPoints = self.glyphs(node).shape[1]
        displayNode.SetGlyphType(displayNode.GlyphTypeSphere)
        self.assertNotEqual(self.glyphs(node).shape[1], numberOfPoints)

        # The color is the active scalar of the display node
        displayNode.SetParticlesColorBy("h0")
        self.assertEqual(displayNode.GetActiveScalarName(), "h0")
        self.assertEqual(displayNode.GetScalarRange(), (-300., -100.))
        self.assertEqual(displayNode.GetOutputPolyData().GetPointData().GetScalars().GetName(), "h0")
        displayNode.SetActiveScalarName("scale")
        self.assertEqual(displayNode.GetParticlesColorBy(), "scale")

        # The particles out of the threshold do not have a glyph
        displayNode.SetGlyphType(displayNode.GlyphTypeCylinder)
        displayNode.SetThresholdRange(2.5, 5.)
        displayNode.ThresholdEnabledOn()
        self.assertEqual(displayNode.GetOutputPolyData().GetNumberOfPoints(), 2 * numberOfPoints)

    def test_nodeWithoutData(self):
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLParticlesNode")
        node.CreateDefaultDisplayNodes()
        displayNode = node.GetDisplayNode()
        self.assertTrue(displayNode.IsA("vtkMRMLParticlesDisplayNode"))
        self.assertIsNone(displayNode.GetOutputPolyData())
        str(displayNode)
        displayNode.SetParticlesColorBy("scale")
        displayNode.SetParticlesColorBy(None)
        slicer.app.processEvents()

    def test_scene(self):
        node = self.loadParticles()
        displayNode = node.GetDisplayNode()
        displayNode.SetParticlesType(displayNode.ParticlesTypeVessel)
        displayNode.SetScaleFactor(0.5)
        displayNode.SetParticleSize(2.)
        displayNode.SetParticlesColorBy("scale")
        points = slicer.util.arrayFromModelPoints(node).copy()

        copy = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLParticlesDisplayNode")
        copy.Copy(displayNode)
        for getter in ("GetParticlesType", "GetScaleFactor", "GetParticleSize", "GetParticlesColorBy", "GetVectorsCoordinateSystem"):
            self.assertEqual(getattr(copy, getter)(), getattr(displayNode, getter)(), getter)
        slicer.mrmlScene.RemoveNode(copy)

        scene = os.path.join(self.folder, "scene.mrml")
        self.assertTrue(slicer.util.saveNode(node, os.path.join(self.folder, "saved.vtk")))
        self.assertTrue(slicer.util.saveScene(scene))
        slicer.mrmlScene.Clear(0)
        slicer.util.loadScene(scene)
        nodes = slicer.util.getNodesByClass("vtkMRMLParticlesNode")
        self.assertEqual(len(nodes), 1)
        np.testing.assert_allclose(slicer.util.arrayFromModelPoints(nodes[0]), points, atol=1e-4)
        self.assertEqual(nodes[0].GetDisplayNode().GetParticlesColorBy(), "scale")
        self.assertCylinders(nodes[0], "hevec0", 0.5, 1.)

    def test_reader(self):
        manager = slicer.app.ioManager()
        for name in ("a.vtk", "b.vtp"):
            fileName = self.createFile(name)
            # Particles are read only on request
            self.assertEqual(manager.fileType(fileName), "ModelFile")
            self.assertTrue(slicer.util.loadNodeFromFile(fileName, "ParticlesFile").IsA("vtkMRMLParticlesNode"))
        textFile = os.path.join(self.folder, "notes.txt")
        with open(textFile, "w") as f:
            f.write("text")
        self.assertFalse(manager.loadNodes("ParticlesFile", {"fileName": textFile}))

        slicer.mrmlScene.Clear(0)
        nodes = vtk.vtkCollection()
        self.assertTrue(manager.loadNodes("ParticlesFile", {"fileName": self.createFile("c.vtk"), "name": "my particles"}, nodes))
        self.assertEqual(nodes.GetItemAsObject(0).GetName(), "my particles")

    def test_widget(self):
        node = self.loadParticles()
        displayNode = node.GetDisplayNode()
        displayNode.SetParticlesType(displayNode.ParticlesTypeFissure)
        displayNode.SetParticlesColorBy("h0")
        widget = slicer.modules.particlesdisplay.createNewWidgetRepresentation()
        widget.setMRMLScene(slicer.mrmlScene)
        combo = slicer.util.findChild(widget, "InputModelComboBox")
        color = slicer.util.findChild(widget, "ColorComboBox")
        particlesType = slicer.util.findChild(widget, "TypeComboBox")
        for _ in range(2):
            combo.setCurrentNode(None)
            combo.setCurrentNode(node)
            # The selection shows the display node, it does not change it
            self.assertEqual([color.itemText(i) for i in range(color.count)], ["scale", "h0"])
            self.assertEqual(color.currentText, "h0")
            self.assertEqual(particlesType.currentText, "Fissures")
            self.assertEqual(displayNode.GetParticlesColorBy(), "h0")
        color.setCurrentText("scale")
        particlesType.setCurrentText("Vessels")
        slicer.util.findChild(widget, "ParticlesScaleSlider").setValue(2.)
        self.assertEqual(displayNode.GetParticlesColorBy(), "scale")
        self.assertEqual(displayNode.GetParticlesType(), displayNode.ParticlesTypeVessel)
        self.assertEqual(displayNode.GetScaleFactor(), 2.)
        slicer.mrmlScene.Clear(0)
        self.assertFalse(color.enabled)
        widget.deleteLater()


if __name__ == "__main__":
    unittest.main()
