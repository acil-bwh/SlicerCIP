# -*- coding: utf-8 -*-
import logging

import numpy as np
import qt, slicer, vtk

from CIP.logic.SlicerUtil import SlicerUtil

class PreProcessingWidget():
    
    def __init__(self, moduleName, parentWidget = None):
        """Widget constructor (existing module)"""
#        EventsTrigger.__init__(self)
        
        if not parentWidget:
            self.parent = slicer.qMRMLWidget()
            self.parent.setLayout(qt.QVBoxLayout())
            self.parent.setMRMLScene(slicer.mrmlScene)
        else:
            self.parent = parentWidget
        self.__moduleName__ = moduleName
        self.layout = self.parent.layout()
        self.logic = PreProcessingLogic(moduleName)

    def setup(self):

        self.FilteringFrame = qt.QFrame()
        self.FilteringFrame.setLayout(qt.QVBoxLayout())
        self.FilteringFrame.enabled = False
        self.FilteringFrame.setObjectName('FilteringFrame')
        self.FilteringFrame.setStyleSheet('#FilteringFrame {border: 1px solid lightGray; }')
        self.layout.addWidget( self.FilteringFrame )    
    
        filterLabel = qt.QLabel()
        filterLabel.setText('Filtering')
        self.FilteringFrame.layout().addWidget(filterLabel)
    
        radioButtonsGroup = qt.QGroupBox()
        radioButtonsGroup.setLayout(qt.QHBoxLayout())
        radioButtonsGroup.setFixedWidth(120)
        radioButtonsGroup.setObjectName('radioButtonsGroup')
        radioButtonsGroup.setStyleSheet('#radioButtonsGroup {border: 1px solid white; }')   
    
        self.filterOnRadioButton = qt.QRadioButton()
        self.filterOnRadioButton.setText('On')
        self.filterOnRadioButton.setChecked(0)
        radioButtonsGroup.layout().addWidget(self.filterOnRadioButton)
        
        self.filterOffRadioButton = qt.QRadioButton()
        self.filterOffRadioButton.setText('Off')
        self.filterOffRadioButton.setChecked(1)
        radioButtonsGroup.layout().addWidget(self.filterOffRadioButton)
    
        self.FilteringFrame.layout().addWidget(radioButtonsGroup)          
        
        self.filterOptionsFrame = qt.QFrame()
        self.filterOptionsFrame.setLayout(qt.QVBoxLayout())
        self.filterOptionsFrame.setObjectName('filterOptionsFrame')
        self.filterOptionsFrame.setStyleSheet('#filterOptionsFrame {border: 0.5px solid lightGray; }')   
        self.filterOptionsFrame.hide()
    
        self.FilteringFrame.layout().addWidget(self.filterOptionsFrame)
        
        self.filterApplication = qt.QCheckBox()
        self.filterApplication.setText('Filter for Phenotype Analysis')
        self.filterApplication.setChecked(0)
        self.filterOptionsFrame.layout().addWidget(self.filterApplication)     
        
        filterOptionsGroup = qt.QGroupBox()
        filterOptionsGroup.setLayout(qt.QHBoxLayout())
        filterOptionsGroup.setFixedWidth(220)
        filterOptionsGroup.setObjectName('filterOptionsGroup')
        filterOptionsGroup.setStyleSheet('#filterOptionsGroup {border: 1px solid white; }')
    
        self.NLMFilterRadioButton = qt.QRadioButton()
        self.NLMFilterRadioButton.setText('NLM')
        self.NLMFilterRadioButton.setChecked(1)
        filterOptionsGroup.layout().addWidget(self.NLMFilterRadioButton)
        
        self.MedianFilterRadioButton = qt.QRadioButton()
        self.MedianFilterRadioButton.setText('Median')
        self.MedianFilterRadioButton.setChecked(0)
        filterOptionsGroup.layout().addWidget(self.MedianFilterRadioButton)
    
        self.GaussianFilterRadioButton = qt.QRadioButton()
        self.GaussianFilterRadioButton.setText('Gaussian')
        self.GaussianFilterRadioButton.setChecked(0)
        filterOptionsGroup.layout().addWidget(self.GaussianFilterRadioButton)
    
        self.filterOptionsFrame.layout().addWidget(filterOptionsGroup)  
    
        # Filter Params    
        FilterParams = qt.QFrame()
        FilterParams.setLayout(qt.QVBoxLayout())
        self.filterOptionsFrame.layout().addWidget(FilterParams)
        
        DimGroupBox = qt.QGroupBox()
        DimGroupBox.setLayout(qt.QHBoxLayout())
        DimGroupBox.setFixedWidth(180)
        DimGroupBox.setObjectName('DimGroupBox')
        DimGroupBox.setStyleSheet('#DimGroupBox {border: 1px solid white; }')
        FilterParams.layout().addWidget(DimGroupBox)    
    
        FilterDimensionLabel = qt.QLabel()
        FilterDimensionLabel.setText('Dimensions: ')
        FilterDimensionLabel.setToolTip('Choose if the filter has to operate in 2D or 3D.')
        DimGroupBox.layout().addWidget(FilterDimensionLabel)
        
        self.Filt2DOption = qt.QPushButton()
        self.Filt2DOption.setText('2D')
        self.Filt2DOption.setCheckable(1)
        self.Filt2DOption.setChecked(1)
        self.Filt2DOption.setAutoExclusive(1) 
        self.Filt2DOption.setFixedWidth(45)
        DimGroupBox.layout().addWidget(self.Filt2DOption)
    
        self.Filt3DOption = qt.QPushButton()
        self.Filt3DOption.setText('3D')
        self.Filt3DOption.setCheckable(1)
        self.Filt3DOption.setChecked(0)
        self.Filt3DOption.setFixedWidth(45)
        self.Filt3DOption.setAutoExclusive(1)    
        DimGroupBox.layout().addWidget(self.Filt3DOption)
    
        StrengthGroupBox = qt.QGroupBox()
        StrengthGroupBox.setLayout(qt.QHBoxLayout())
        StrengthGroupBox.setFixedWidth(270)
        StrengthGroupBox.setObjectName('StrengthGroupBox')
        StrengthGroupBox.setStyleSheet('#StrengthGroupBox {border: 1px solid white; }')
        FilterParams.layout().addWidget(StrengthGroupBox)
    
        FilterStrengthLabel = qt.QLabel()
        FilterStrengthLabel.setText('Strength: ')
        FilterStrengthLabel.setToolTip('Choose strength of the filtering process.')
        StrengthGroupBox.layout().addWidget(FilterStrengthLabel)  
    
        self.SmoothOption = qt.QPushButton()
        self.SmoothOption.setText('Smooth')
        self.SmoothOption.setCheckable(1)
        self.SmoothOption.setChecked(1)
        self.SmoothOption.setAutoExclusive(1) 
        self.SmoothOption.setFixedWidth(60)
        StrengthGroupBox.layout().addWidget(self.SmoothOption)
        
        self.MediumOption = qt.QPushButton()
        self.MediumOption.setText('Medium')
        self.MediumOption.setCheckable(1)
        self.MediumOption.setChecked(0)
        self.MediumOption.setFixedWidth(60)
        self.MediumOption.setAutoExclusive(1)    
        StrengthGroupBox.layout().addWidget(self.MediumOption)
    
        self.HeavyOption = qt.QPushButton()
        self.HeavyOption.setText('Heavy')
        self.HeavyOption.setCheckable(1)
        self.HeavyOption.setChecked(0)
        self.HeavyOption.setFixedWidth(60)
        self.HeavyOption.setAutoExclusive(1)    
        StrengthGroupBox.layout().addWidget(self.HeavyOption)
    
        # Downsampling option for label map creation
        self.LMCreationFrame = qt.QFrame()
        self.LMCreationFrame.setLayout(qt.QVBoxLayout())
        self.LMCreationFrame.enabled = False
        self.LMCreationFrame.setObjectName('LMCreationFrame')
        self.LMCreationFrame.setStyleSheet('#LMCreationFrame {border: 1px solid lightGray; }')
        self.parent.layout().addWidget(self.LMCreationFrame)    
        
        LMCreationLabel = qt.QLabel()
        LMCreationLabel.setText('Label Map Creation:')
        self.LMCreationFrame.layout().addWidget(LMCreationLabel)    
            
        self.DownSamplingGroupBox = qt.QGroupBox()
        self.DownSamplingGroupBox.setLayout(qt.QHBoxLayout())
        self.DownSamplingGroupBox.setFixedWidth(130)
        self.DownSamplingGroupBox.setObjectName('DownSamplingGroupBox')
        self.DownSamplingGroupBox.setStyleSheet('#DownSamplingGroupBox {border: 1px solid white; }')
        self.DownSamplingGroupBox.setToolTip('Choose between fast and slow label map creation.')
        self.LMCreationFrame.layout().addWidget(self.DownSamplingGroupBox)
     
        self.FastOption = qt.QRadioButton()
        self.FastOption.setText('Fast')
        self.FastOption.setCheckable(1)
        self.FastOption.setChecked(0)
        self.DownSamplingGroupBox.layout().addWidget(self.FastOption)     
    
        self.SlowOption = qt.QRadioButton()
        self.SlowOption.setText('Slow')
        self.SlowOption.setCheckable(1)
        self.SlowOption.setChecked(1)
        self.DownSamplingGroupBox.layout().addWidget(self.SlowOption)
        
        self.filterOnRadioButton.connect('toggled(bool)', self.showFilterParams)
        self.filterOffRadioButton.connect('toggled(bool)', self.hideFilterParams)
        
    def showFilterParams(self):
        self.hideFilterOptions(False)
    
    def hideFilterParams(self):
        self.hideFilterOptions(True)

    def hideFilteringFrame(self, hide):
        """ Show/Hide the filtering frame 
            param show: True/False
        """
        self.FilteringFrame.setHidden(hide)
    
    def enableFilteringFrame(self,enabled):
        """ Enable/Disable the filtering frame 
            param enabled: True/False
        """
        self.FilteringFrame.setEnabled(enabled)

    def hideFilterOptions(self, hide):
        """ Show/Hide the filtering options 
            param show: True/False
        """
        self.filterOptionsFrame.setHidden(hide)
 
    def enableFilterOptions(self,enabled):
        """ Enable/Disable the filtering options 
            param enabled: True/False
        """
        self.filterOptionsFrame.setEnabled(enabled)
        
    def showLMFrame(self,show):
        """ Show/Hide the options for labelmap creation 
            param enabled: True/False
        """
        self.LMCreationFrame.setVisible(show)
        
    def enableLMFrame(self,enabled):
        """ Enable/Disable the options for labelmap creation
            param enabled: True/False
        """
        self.LMCreationFrame.setEnabled(enabled)
        
    @property
    def isFilterEnabled(self):
        """ True if the user asked for the CT to be filtered (at least to create the lung labelmap) """
        return self.filterOnRadioButton.checked

    def getVolumeForLabelMap(self, ct):
        """ Get the volume that has to be used to create the lung labelmap, filtering the CT if the user asked for it
        :param ct: original volume. It is never modified
        :return: ct or a new volume
        """
        return self.filterInputCT(ct) if self.isFilterEnabled else ct

    def getVolumeForAnalysis(self, ct):
        """ Get the volume that has to be used to compute the measurements. The CT is filtered only if the user also checked
        "Filter for Phenotype Analysis"
        :param ct: original volume. It is never modified
        :return: ct or a new volume
        """
        return self.filterInputCT(ct) if self.isFilterEnabled and self.filterApplication.checked else ct

    def filterInputCT(self,inputCT):
        """ Filter a CT with the current options of the panel.
        The input volume is not modified: THE RESULT IS THE RETURNED VOLUME. If inputCT is already the result of this function, the
        filter is applied to the original volume, so a CT is never filtered twice.
        :param inputCT: vtkMRMLScalarVolumeNode
        :return: filtered volume. The same node is used every time that a CT is filtered
        """
        if self.NLMFilterRadioButton.checked:
            method = 'NLM'

            sr = [3,3,3]
            cr = [5,5,5]
            if self.Filt2DOption.checked:
                # KNOWN ISSUE (see Docs/KnownIssues.md): it is a radius, so the 2D filter also uses the previous and next slices
                sr[2] = 1
                cr[2] = 1

            noise_power = 3.0 # Smooth filtering
            nlm_h = 0.8
            nlm_ps = 2.0
            if self.MediumOption.checked: # Medium strength
                noise_power = 4.0
                nlm_h = 1.0
            elif self.HeavyOption.checked: # Heavy strength
                noise_power = 5.0
                nlm_h = 1.2

            parameters = dict(s_rad=sr,c_rad=cr,noisePower=noise_power,h=nlm_h,ps=nlm_ps)

        elif self.MedianFilterRadioButton.checked:
            method = 'Median'
            neighborhood = [1,1,1]

            if self.MediumOption.checked: # Medium strength
                neighborhood = [2,2,2]
            elif self.HeavyOption.checked: # Heavy strength
                neighborhood = [3,3,3]

            if self.Filt2DOption.checked: # 2D filtering
                # KNOWN ISSUE (see Docs/KnownIssues.md): it is a radius, so the 2D filter also uses the previous and next slices
                neighborhood[2] = 1

            parameters = dict(n_rad=neighborhood)

        else:
            method = 'Gaussian'
            # KNOWN ISSUE (see Docs/KnownIssues.md): the filter is always 3D
            s = 1.0

            if self.MediumOption.checked: # Medium strength
                s = 2.0
            elif self.HeavyOption.checked: # Heavy strength
                s = 3.0
            parameters = dict(sigma=s)

        return self.logic.getFilteredCT(inputCT, method, **parameters)

    def createPartialLM(self,inputCT,labelMap):
        speed = 'Slow'
        if self.FastOption.checked:
            speed = 'Fast'
        self.logic.generatePartialLungLabelMap(inputCT,labelMap,speed)
        # Display the CT of the user, even if the labelmap was created from the filtered volume
        SlicerUtil.displayBackgroundVolume(self.logic.getOriginalCT(inputCT).GetID())
        
    def warningMessageForLM(self):
        """ Ask the user if a labelmap should be created
        :return: qt.QMessageBox.Yes or qt.QMessageBox.No
        """
        if slicer.util.confirmYesNoDisplay('Do you want to create a lung label map?', windowTitle=self.__moduleName__):
            return qt.QMessageBox.Yes
        return qt.QMessageBox.No

#############################
##
class PreProcessingLogic(object):

    # Reference from a filtered volume to the original one
    ORIGINAL_CT_REFERENCE_ROLE = "CIP.OriginalCT"

    def __init__(self, moduleName):
        self.__moduleName__ = moduleName
        self.__filteredCTs__ = {}   # Id of each volume created by getFilteredCT: (modification time, description of the filter)

    def getOriginalCT(self, ct):
        """ Get the original CT if the volume was created by getFilteredCT. Otherwise, the same volume """
        original = ct.GetNodeReference(self.ORIGINAL_CT_REFERENCE_ROLE)
        return original if original is not None else ct

    def getFilteredCT(self, ct, method, **parameters):
        """ Get a volume with the CT filtered once. The CT is not modified
        :param ct: original volume, or a volume created by this method
        :param method: 'NLM', 'Median' or 'Gaussian'
        :param parameters: see filterCT
        :return: vtkMRMLScalarVolumeNode, with the current geometry and transform of the CT. There is only one filtered volume
        for each CT
        """
        ct = self.getOriginalCT(ct)
        if ct.GetNodeReferenceID(self.ORIGINAL_CT_REFERENCE_ROLE):
            logging.warning("{} was already filtered and the original volume is not in the scene. It will not be filtered again"
                            .format(ct.GetName()))
            return ct

        # The modification time of an image is unique in a Slicer session. The geometry is not part of the image, and the result
        # depends on it because the size of some filters is in mm
        ijkToRAS = vtk.vtkMatrix4x4()
        ct.GetIJKToRASMatrix(ijkToRAS)
        geometry = tuple(ijkToRAS.GetElement(i, j) for i in range(4) for j in range(4))
        description = (ct.GetImageData().GetMTime(), geometry, method, repr(sorted(parameters.items())))
        filteredCT = None
        for nodeID, (filteredTime, previousDescription) in self.__filteredCTs__.items():
            node = slicer.mrmlScene.GetNodeByID(nodeID)
            if node is not None and node.GetNodeReference(self.ORIGINAL_CT_REFERENCE_ROLE) == ct \
                    and node.GetImageData() is not None and node.GetImageData().GetMTime() == filteredTime:
                if previousDescription == description:
                    # The CT was already filtered with the same parameters
                    self.__copyGeometry__(ct, node)
                    return node
                filteredCT = node

        if filteredCT is None:
            filteredCT = SlicerUtil.cloneVolume(ct, ct.GetName() + "_filtered")
            filteredCT.SetNodeReferenceID(self.ORIGINAL_CT_REFERENCE_ROLE, ct.GetID())
        try:
            self.filterCT(ct, method, output_ct=filteredCT, **parameters)
        except Exception:
            # Do not leave a volume that looks like a filtered one
            slicer.mrmlScene.RemoveNode(filteredCT)
            raise
        self.__copyGeometry__(ct, filteredCT)
        self.__filteredCTs__[filteredCT.GetID()] = (filteredCT.GetImageData().GetMTime(), description)
        return filteredCT

    @staticmethod
    def __copyGeometry__(ct, filteredCT):
        """ Place the filtered volume in the same position as the CT """
        ijkToRAS = vtk.vtkMatrix4x4()
        ct.GetIJKToRASMatrix(ijkToRAS)
        filteredCT.SetIJKToRASMatrix(ijkToRAS)
        filteredCT.SetAndObserveTransformNodeID(ct.GetTransformNodeID())

    def filterCT(self,input_ct,method,s_rad=[3,3,3],c_rad=[5,5,5],noisePower=3.0,h=0.8,ps=2.0,n_rad=[1,1,1],sigma=1.0,output_ct=None):
        """ Apply a filter
        :param output_ct: volume where the result will be saved. If it is None, a new one is created
        :return: output volume
        """
        if output_ct is None:
            output_ct = SlicerUtil.cloneVolume(input_ct, input_ct.GetName() + "_filtered")
        if method=='NLM': # NLM Filter
            parameters = {
                      "ctFileName": input_ct.GetID(),
                      "outputFileName": output_ct.GetID(),
                      "iSigma": noisePower,
                      "iRadiusSearch": s_rad,
                      "iRadiusComp": c_rad,
                      "iH": h,
                      "iPs": ps,
                      }
            SlicerUtil.runCLI("GenerateNLMFilteredImage", parameters)

        elif method=='Median': # Median Filter
            parameters = {
                        "inputVolume": input_ct.GetID(),
                        "outputVolume": output_ct.GetID(),
                        "neighborhood": n_rad, 
                        }
            SlicerUtil.runCLI("MedianImageFilter", parameters)
        elif method=='Gaussian':
            parameters = {
                      "inputVolume": input_ct.GetID(),
                      "outputVolume": output_ct.GetID(),
                      "sigma": sigma,
                      }
            SlicerUtil.runCLI("GaussianBlurImageFilter", parameters)
        else:
            raise ValueError("Unknown filter: {}".format(method))
        return output_ct

    def generatePartialLungLabelMap(self, input_ct, label_map, speed):
        """Create partial lung label map from input ct image
        :param input_ct: ct image
        :param label_map: node for the created labelmap. It has always the same geometry as the ct
        :param speed: 'Fast' (the program works with a ct downsampled by 2 in the axial plane) or 'Slow'
        """
        if speed != 'Fast':
            self.runPartialLungLabelMapCLI(input_ct, label_map)
            return

        downsampledCT = self.downsampleCT(input_ct)
        try:
            self.runPartialLungLabelMapCLI(downsampledCT, label_map)
        finally:
            slicer.mrmlScene.RemoveNode(downsampledCT)
        self.upsampleLabel(label_map, input_ct)

    def runPartialLungLabelMapCLI(self, input_ct, label_map):
        """ Run the program that creates the labelmap """
        parameters = {
              "ctFileName": input_ct.GetID(),
              "outputLungMaskFileName": label_map.GetID(),
              }
        SlicerUtil.runCLI("GeneratePartialLungLabelMap", parameters)

    def downsampleCT(self, input_image):
        """Downsample input image by factor 2 in the axial plane
        :param input_image: image to downsample
        :return: new volume
        """
        oldSpacing = input_image.GetSpacing()
        downsampledNode = slicer.mrmlScene.AddNode(slicer.vtkMRMLScalarVolumeNode())
        parameters = {
              "outputPixelSpacing": [oldSpacing[0]*2, oldSpacing[1]*2, oldSpacing[2]],
              "InputVolume": input_image.GetID(),
              "OutputVolume": downsampledNode.GetID(),
        }
        try:
            SlicerUtil.runCLI("ResampleScalarVolume", parameters)
        except Exception:
            slicer.mrmlScene.RemoveNode(downsampledNode)
            raise
        return downsampledNode

    def upsampleLabel(self, labelMap, referenceVolume):
        """Upsample a labelmap by factor 2 in the axial plane, and adjust it to the grid of the original volume.
        :param labelMap: labelmap that was created from the output of downsampleCT. It is modified
        :param referenceVolume: volume that was the input of downsampleCT
        :return: labelMap
        """
        oldSpacing = labelMap.GetSpacing()
        parameters = {
              "outputPixelSpacing": [oldSpacing[0]/2, oldSpacing[1]/2, oldSpacing[2]],
              "InputVolume": labelMap.GetID(),
              "OutputVolume": labelMap.GetID(),
              "interpolationType":'nearestNeighbor',
              }
        SlicerUtil.runCLI("ResampleScalarVolume", parameters)

        # The first voxel is the same in both volumes, but when the number of rows or columns is odd the result can have
        # one more or one less. In that case, remove it or repeat the last one (it is the nearest neighbor)
        shape = slicer.util.arrayFromVolume(referenceVolume).shape
        array = slicer.util.arrayFromVolume(labelMap)
        if array.shape != shape:
            missing = [max(0, size - currentSize) for size, currentSize in zip(shape, array.shape)]
            if max(missing) > 1:
                raise RuntimeError("The size of the labelmap {} does not match the size of the volume {}".format(array.shape, shape))
            array = np.pad(array, [(0, n) for n in missing], mode="edge")[:shape[0], :shape[1], :shape[2]].copy()
            slicer.util.updateVolumeFromArray(labelMap, array)
        ijkToRAS = vtk.vtkMatrix4x4()
        referenceVolume.GetIJKToRASMatrix(ijkToRAS)
        labelMap.SetIJKToRASMatrix(ijkToRAS)
        return labelMap
