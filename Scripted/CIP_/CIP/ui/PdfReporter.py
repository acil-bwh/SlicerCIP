import qt
import slicer

import atexit
import os
import shutil
import tempfile


class PdfReporter(object):
    def __init__(self):
        self.htmlTemplate = None

    def printPdf(self, htmlTemplatePath, values, callbackFunction, pdfOutputPath=None,
                 imagesFileList=None, tempHtmlFolder=None,):
        """
        Print a pdf file with the html stored in htmlPath and the specified values
        :param htmlTemplatePath: path to the html file that contains the template
        :param values: dictionary of values that will be used to build the final html
        :param callbackFunction: function that will be called with the path of the pdf file when it has been created
        :param pdfOutputPath: path to the pdf file that will be created (if none, it will be saved in a temp file
            that is removed when Slicer is closed)
        :param imagesFileList: list of full paths to images that may be needed to generate the report
        :param tempHtmlFolder: folder where all the intermediate files will be stored. If none, a temporary folder will be used
        :return: True if the report was created. Otherwise, the error is displayed and callbackFunction is not called
        """
        isTemporaryFolder = tempHtmlFolder is None
        if isTemporaryFolder:
            tempHtmlFolder = tempfile.mkdtemp()
        if pdfOutputPath is None:
            pdfOutputPath = os.path.join(tempHtmlFolder, "report.pdf")

        try:
            self.__writePdf__(htmlTemplatePath, values, pdfOutputPath, imagesFileList, tempHtmlFolder)
        except OSError as ex:
            slicer.util.errorDisplay("The report could not be created: {}".format(ex))
            return False
        finally:
            if isTemporaryFolder:
                if os.path.dirname(pdfOutputPath) == tempHtmlFolder:
                    # The report will be opened by another program
                    atexit.register(shutil.rmtree, tempHtmlFolder, ignore_errors=True)
                else:
                    shutil.rmtree(tempHtmlFolder, ignore_errors=True)

        callbackFunction(pdfOutputPath)
        return True

    def __writePdf__(self, htmlTemplatePath, values, pdfOutputPath, imagesFileList, tempHtmlFolder):
        """ Create the pdf file. An OSError is raised if there is any problem with the files """
        # Generate the Html
        with open(htmlTemplatePath, "r", encoding="utf-8") as f:
            html = f.read()
        for key, value in values.items():
            html = html.replace(key, value)

        # If we need images, copy them to the temporary folder
        if imagesFileList:
            for im in imagesFileList:
                fileName = os.path.basename(im)
                shutil.copy(im, os.path.join(tempHtmlFolder, fileName))

        # A previous report could be mistaken for the new one if it cannot be replaced
        if os.path.exists(pdfOutputPath):
            os.remove(pdfOutputPath)

        printer = qt.QPrinter(qt.QPrinter.PrinterResolution)
        printer.setOutputFormat(qt.QPrinter.PdfFormat)
        printer.setPageSize(qt.QPageSize(qt.QPageSize.A4))
        printer.setOutputFileName(pdfOutputPath)

        doc = qt.QTextDocument()
        doc.baseUrl = qt.QUrl.fromLocalFile(tempHtmlFolder+"/")
        doc.setHtml(html)
        doc.setPageSize(printer.pageRect(qt.QPrinter.DevicePixel).size())  # hide the page number
        doc.print(printer)
        if not os.path.exists(pdfOutputPath) or os.path.getsize(pdfOutputPath) == 0:
            raise OSError("the file {} could not be written".format(pdfOutputPath))
