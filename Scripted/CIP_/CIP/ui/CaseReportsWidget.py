import contextlib, csv, logging, os, pathlib, sqlite3, time
from collections import OrderedDict

import qt, ctk, slicer, vtk

from CIP.logic import EventsTrigger
from CIP.logic.SlicerUtil import SlicerUtil
from CIP.ui.CollapsibleMultilineText import CollapsibleMultilineText

class CaseReportsStorageError(RuntimeError):
    """ The results could not be read from or written to the database. The message can be shown to the user """
    pass


class CaseReportsWidget(EventsTrigger):
    # Events triggered by the widget
    EVENT_SAVE_BUTTON_CLICKED = 1
    EVENT_SHOW_REPORT = 2
    EVENT_HIDE_REPORT = 3
    EVENT_CLEAN_CACHE = 4
    EVENT_PRINT_BUTTON_CLICKED = 5

    @property
    def TIMESTAMP_COLUMN_NAME(self):
        return self.logic.TIMESTAMP_COLUMN_KEY

    def __init__(self, dbTableName, columnsDict, parentWidget = None, dbFilePath=None):
        """
        Widget constructor
        :param dbTableName: name of the table that will store the information of the module
        :param columnsDict: dictionary of colummKey-ColumnDescription (note that column keys cannot contain special
        characters, white spaces, etc.)
        :param parentWidget: widget where this ReportsWidget will be inserted
        :param dbFilePath: full path of the file that will store the database that is using the widget.
                           by default, it will be in the settings folder
        """
        EventsTrigger.__init__(self)
        
        if not parentWidget:
            self.parent = slicer.qMRMLWidget()
            self.parent.setLayout(qt.QVBoxLayout())
            self.parent.setMRMLScene(slicer.mrmlScene)
        else:
            self.parent = parentWidget
        self.layout = self.parent.layout()

        self._showWarningWhenIncompleteColumns_ = True
        self.logic = CaseReportsLogic(dbTableName, columnsDict, dbFilePath=dbFilePath)
        self.__initEvents__()
        self.reportWindow = CaseReportsWindow(self)
        self.reportWindow.objectName = "caseReportsWindow"

    @property
    def showWarningWhenWrongColumns(self):
        return self._showWarningWhenIncompleteColumns_

    def setup(self):
        self.mainFrame = qt.QFrame()
        frameLayout = qt.QGridLayout()
        self.mainFrame.setLayout(frameLayout)
        self.layout.addWidget(self.mainFrame)

        self.saveButton = ctk.ctkPushButton()
        self.saveButton.text = "Save"
        self.saveButton.toolTip = "Save the current table"
        self.saveButton.objectName = "reportSaveButton"
        self.saveButton.setIcon(qt.QIcon("{0}/Save.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.saveButton.setIconSize(qt.QSize(24, 24))
        frameLayout.addWidget(self.saveButton, 0, 0)

        self.openButton = ctk.ctkPushButton()
        self.openButton.text = "Open"
        self.openButton.toolTip = "Open all the results saved"
        self.openButton.objectName = "reportOpenButton"
        self.openButton.setIcon(qt.QIcon("{0}/open_file.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.openButton.setIconSize(qt.QSize(24,24))
        frameLayout.addWidget(self.openButton, 0, 1)

        self.exportButton = ctk.ctkPushButton()
        self.exportButton.text = "Export"
        self.exportButton.toolTip = "Export all the saved results to a CSV file"
        self.exportButton.objectName = "reportExportButton"
        self.exportButton.setIcon(qt.QIcon("{0}/export-csv.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.exportButton.setIconSize(qt.QSize(24,24))
        frameLayout.addWidget(self.exportButton, 0, 2)

        self.removeButton = ctk.ctkPushButton()
        self.removeButton.setIcon(qt.QIcon("{0}/delete.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.removeButton.setIconSize(qt.QSize(24,24))
        self.removeButton.text = "Clean cache"
        frameLayout.addWidget(self.removeButton, 0, 3)

        self.printButton = ctk.ctkPushButton()
        self.printButton.text = "Print"
        self.printButton.toolTip = "Print report"
        self.printButton.objectName = "reportPrintButton"
        self.printButton.setIcon(qt.QIcon("{0}/print.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.printButton.setIconSize(qt.QSize(24,24))
        self.printButton.setVisible(False)  # By default, this button will be hidden
        frameLayout.addWidget(self.printButton, 0, 4)

        self.additionalComentsLabel = qt.QLabel("Additional comments:")
        self.additionalComentsLabel.setStyleSheet("margin-top: 3px")
        frameLayout.addWidget(self.additionalComentsLabel, 1, 0, 1, 2)
        self.additionalComentsTextEdit = CollapsibleMultilineText()
        frameLayout.addWidget(self.additionalComentsTextEdit, 1, 1, 1, 3)

        # Only visible when it is not possible to save the results
        self.storageWarningLabel = qt.QLabel()
        self.storageWarningLabel.objectName = "reportStorageWarningLabel"
        self.storageWarningLabel.setWordWrap(True)
        self.storageWarningLabel.setStyleSheet("color: red")
        frameLayout.addWidget(self.storageWarningLabel, 2, 0, 1, 5)
        self.__refreshStorageWarning__()

        self.openButton.connect('clicked()', self.onShowStoredData)
        self.saveButton.connect('clicked()', self.onSave)
        self.exportButton.connect('clicked()', self.onExport)
        self.printButton.connect('clicked()', self.onPrintReport)
        self.removeButton.connect('clicked()', self.onRemoveStoredData)

    def cleanup(self):
        self.reportWindow.cleanup()
        self.logic.cleanup()

    def __refreshStorageWarning__(self):
        """ Tell the user in the panel if the results cannot be saved """
        error = self.logic.storageError
        self.storageWarningLabel.setText("The results cannot be saved. {}".format(error) if error else "")
        self.storageWarningLabel.setVisible(bool(error))

    def __initEvents__(self):
        """Init all the structures required for events mechanism"""
        events = [attr for attr in dir(self) if not callable(getattr(self, attr)) and attr.startswith("EVENT_")]
        for i in range(len(events)):
            events[i] = eval('self.{}'.format(events[i]))
        self.setEvents(events)

    def insertRow(self, **kwargs):
        """ Save a record.
        The function will expect to be invoked with key-value parameters with the name of the columns.
        Ex: self.reportsWidget.insertRow(
                caseId = caseName,
                regionType = stat.LabelCode,
                label = stat.LabelDescription)
        :param kwargs:
        :return: 0 = OK; 1 = Warning (some values do not belong to any column, and they were not saved)
        If the record cannot be saved, a CaseReportsStorageError is raised and nothing is stored
        """
        return self.insertRows([kwargs])

    def insertRows(self, rows):
        """ Save several records at once: either all of them are saved or none of them is
        :param rows: list of dictionaries with the same contents as the parameters of insertRow
        :return: see insertRow
        """
        s = self.additionalComentsTextEdit.toPlainText()
        s = s.replace("\r\n", "  ").replace("\n", "  ")
        rows = [dict(row) for row in rows]
        for row in rows:
            row[self.logic.ADDITIONAL_COMMENTS_COLUMN_KEY] = s
        return self.logic.insertRows(rows)

    def enableSaveButton(self, enabled):
        """ Enable/Disable the "Save" button
        :param enabled: True/False
        """
        self.saveButton.setEnabled(enabled)

    def showPrintButton(self, visible):
        """ Show/Hide the Print Button
        :param enabled: True/False
        """
        self.printButton.setVisible(visible)

    def showWarnigMessages(self, showMessages):
        """ Show/Hide warning messages when the columns passed when saving some values are not exactly the ones expected
        :param showMessages: True/False
        """
        self._showWarningWhenIncompleteColumns_ = showMessages
        self.logic.showWarningWhenIncompleteColumns = showMessages

    def hideReportsWindow(self):
        """ Hide the reports window
        """
        self.reportWindow.hide()
        self.triggerEvent(self.EVENT_HIDE_REPORT)

    @staticmethod
    def getColumnKeysNormalizedDictionary(columnList):
        """
        From a list of column descriptive names, build a dictionary ColumnKey-ColumnDescription, where ColumnDescription
        will contain the provided columnList and ColumnKey will be the normalized (removing non-alphanumeric symbols)
        :param columnList: list of column descriptions
        :return: OrderedDictionary of columnKey-ColumnDescription
        """
        return CaseReportsLogic.getColumnKeysNormalized(columnList)

    ###############
    # EVENTS
    def onSave(self):
        """ Trigger the event of saving some stored data.
        The widget just triggers the signal, it is the responsibility of the parent to save the desired data
        If the parent does not handle a storage error, it is shown here
        :return:
        """
        try:
            self.triggerEvent(self.EVENT_SAVE_BUTTON_CLICKED)
        except CaseReportsStorageError as ex:
            slicer.util.errorDisplay("The results were NOT saved. {}".format(ex), windowTitle="Save results")

    def onExpandRows(self):
        self.reportWindow.tableView.resizeRowsToContents()

    def onShowStoredData(self):
        """ Show the dialog window with all the information stored so far
        :return:
        """
        try:
            self.logic.refresh()
        except CaseReportsStorageError as ex:
            slicer.util.errorDisplay(str(ex), windowTitle="Open results")
        # The table could have been removed from the view when the scene was closed
        self.reportWindow.tableView.setMRMLTableNode(self.logic.tableNode)
        self.reportWindow.show()
        self.triggerEvent(self.EVENT_SHOW_REPORT)

    def onExport(self):
        """ Export the current csv file to a customized and formatted file
        :return:
        """
        fileName = qt.QFileDialog.getSaveFileName(slicer.util.mainWindow(), "Export to CSV file", "",
                                                  "Comma-separated values (*.csv);;Tab-separated values (*.tsv)")
        if fileName:
            if not os.path.splitext(fileName)[1]:
                fileName += ".csv"
            try:
                self.logic.exportCSV(fileName)
            except (CaseReportsStorageError, OSError) as ex:
                slicer.util.errorDisplay("The data could not be exported. {}".format(ex), windowTitle="Export results")
                return
            slicer.util.infoDisplay("The data were exported successfully", windowTitle="Data exported")

    def onPrintReport(self):
        self.triggerEvent(self.EVENT_PRINT_BUTTON_CLICKED)

    def onRemoveStoredData(self):
        """ Remove all the results of this module that are stored in the database
        :return:
        """
        if slicer.util.confirmYesNoDisplay(
                "Are you sure you want to clear the stored data? (This operation cannot be undone)",
                windowTitle="Remove stored data"):
            try:
                self.logic.clear()
            except CaseReportsStorageError as ex:
                slicer.util.errorDisplay("The data were NOT removed. {}".format(ex), windowTitle="Remove stored data")
                return
            message = "The data were removed successfully"
            copies = self.logic.getOtherDatabaseCopies()
            if copies:
                message += ".\n\nThese copies of the database, made by the program or by previous versions, were not modified " \
                           "and they may still contain results:\n" + "\n".join(copies)
            slicer.util.infoDisplay(message, windowTitle="Data removed")
            self.triggerEvent(self.EVENT_CLEAN_CACHE)


#############################
##
class CaseReportsLogic(object):
    """ Storage of the results of a module in a table of a SQLite database.
    The rows are appended (the existing ones are never rewritten) and the columns are always matched by name. The columns of the
    database that the module does not use (saved by another version of the module) are kept.
    A copy of the database is made the first time that the columns of an existing table have to be modified.
    """
    def __init__(self, dbTableName, columnsDict, dbFilePath=None):
        """
        Constructor. It does not fail if the database cannot be used: see storageError
        :param dbTableName: name of the table in the database
        :param columnsDict: dictionary of column key-column value
        :param dbFilePath: path to the file that will store the data. By default it will be
                            in the CIP settings folder
        """
        self._dbFilePath_ = SlicerUtil.modulesDbPath() if dbFilePath is None else dbFilePath
        self._dbTableName_ = dbTableName
        logging.debug("Module storage in {}-{}".format(self._dbFilePath_, dbTableName))
        # We need the dictionary to be ordered for the table node
        self.columnsDict = OrderedDict(columnsDict)
        self._initColumns_()
        self._extraColumnKeys_ = []
        self._extraColumnValues_ = []
        self._initTableNode_()

        self.showWarningWhenIncompleteColumns = True

        self._storageError_ = None
        try:
            self.refresh()
            self._checkWritable_()
        except CaseReportsStorageError as ex:
            self._storageError_ = str(ex)
            logging.warning("The results of {} cannot be saved. {}".format(dbTableName, ex))

    @property
    def TIMESTAMP_COLUMN_KEY(self):
        return "Timestamp"

    @property
    def ADDITIONAL_COMMENTS_COLUMN_KEY(self):
        return "AdditionalComments"

    @property
    def _columnKeys_(self):
        return list(self.columnsDict.keys())

    @property
    def _columnDescriptions_(self):
        return list(self.columnsDict.values())

    @property
    def reservedColumnKeys(self):
        return (self.TIMESTAMP_COLUMN_KEY, self.ADDITIONAL_COMMENTS_COLUMN_KEY)

    @property
    def storageError(self):
        """ Reason why the results cannot be saved, or None if the database was available when this object was created """
        return self._storageError_

    @property
    def extraColumnKeys(self):
        """ Columns that exist in the database but are not used by the current version of the module.
        They are not included in tableNode, but they are kept in the database and exported by exportCSV """
        return list(self._extraColumnKeys_)

    def _initTableNode_(self):
        """
        Create the table that displays the stored data. It is an internal node: it is neither listed in the
        node selectors nor saved with the scene
        """
        self.tableNode = slicer.vtkMRMLTableNode()
        self.tableNode.SetName("{}_table".format(self._dbTableName_))
        self.tableNode.SetHideFromEditors(True)
        self.tableNode.SetSaveWithScene(False)
        self.tableNode.SetUseColumnTitleAsColumnHeader(True)
        # The changes made in the view would not be stored, so it is read only
        self.tableNode.SetLocked(True)
        slicer.mrmlScene.AddNode(self.tableNode)

    def _initColumns_(self):
        """
        Check the columns dictionary and append the obligatory columns
        """
        for colKey in self.columnsDict.keys():
            if not colKey.isalnum():
                raise Exception("Column {} is not alphanumeric. The column keys can contain only letters and numbers."
                                .format(colKey))
            if colKey in self.reservedColumnKeys:
                raise Exception("One of the columns is named as one of the reserved fields: {}".format(
                    self.reservedColumnKeys))
        # SQLite does not distinguish between upper and lower case in the names of the columns
        if len(set(key.lower() for key in self.columnsDict)) != len(self.columnsDict):
            raise Exception("There are columns with the same name: {}".format(self._columnKeys_))
        for key in self.reservedColumnKeys:
            self.columnsDict[key] = key

    def cleanup(self):
        """ Remove the internal nodes from the scene """
        if self.tableNode.GetScene():
            self.tableNode.GetScene().RemoveNode(self.tableNode)

    ########## Database
    @staticmethod
    def _quote_(identifier):
        """ Quoted name of a table or a column. The values are never included in the SQL text: they are always bound """
        return '"{}"'.format(identifier.replace('"', '""'))

    @contextlib.contextmanager
    def _connect_(self, readOnly=False):
        """ Open the database (in autocommit mode) and close it at the end. All the SQLite and file system errors are
        converted to CaseReportsStorageError
        """
        connection = None
        try:
            if readOnly:
                uri = pathlib.Path(os.path.abspath(self._dbFilePath_)).as_uri() + "?mode=ro"
                connection = sqlite3.connect(uri, uri=True, timeout=10, isolation_level=None)
            else:
                connection = sqlite3.connect(self._dbFilePath_, timeout=10, isolation_level=None)
            connection.text_factory = lambda data: data.decode("utf-8", "replace")
            yield connection
        except (sqlite3.Error, OSError) as ex:
            raise CaseReportsStorageError("Database: {}. Error: {}".format(self._dbFilePath_, ex)) from ex
        finally:
            if connection is not None:
                connection.close()

    def _getDatabaseColumns_(self, connection):
        """ Names of the columns of the table in the database (empty list if the table does not exist yet) """
        return [row[1] for row in connection.execute("PRAGMA table_info({})".format(self._quote_(self._dbTableName_)))]

    def _getMissingColumns_(self, databaseColumns):
        """ Columns of the module that are not in the database """
        existing = set(name.lower() for name in databaseColumns)
        return [key for key in self.columnsDict if key.lower() not in existing]

    def _checkWritable_(self):
        """ Raise a CaseReportsStorageError if the database cannot be written """
        folder = os.path.dirname(os.path.abspath(self._dbFilePath_))
        if not SlicerUtil.isFolderWritable(folder):
            raise CaseReportsStorageError("It is not possible to write in the folder {}".format(folder))
        if os.path.exists(self._dbFilePath_) and not os.access(self._dbFilePath_, os.W_OK):
            raise CaseReportsStorageError("The database {} is read only".format(self._dbFilePath_))

    @property
    def backupFilePath(self):
        """ Copy of the database that is made before the first change in the columns of this table """
        return "{}.{}-backup".format(self._dbFilePath_, self._dbTableName_)

    def _createBackup_(self, connection):
        """ Copy the whole database, unless there is already a backup """
        if os.path.exists(self.backupFilePath):
            return
        temporaryFile = self.backupFilePath + ".tmp"
        if os.path.exists(temporaryFile):
            os.remove(temporaryFile)
        backup = sqlite3.connect(temporaryFile)
        try:
            connection.backup(backup)
        finally:
            backup.close()
        os.replace(temporaryFile, self.backupFilePath)
        logging.info("Copy of the results database created in {}".format(self.backupFilePath))

    def _prepareTable_(self, connection):
        """ Create the table or add the columns that are missing (inside of a transaction) """
        databaseColumns = self._getDatabaseColumns_(connection)
        table = self._quote_(self._dbTableName_)
        if not databaseColumns:
            connection.execute("CREATE TABLE {} ({})".format(
                table, ", ".join("{} TEXT".format(self._quote_(key)) for key in self.columnsDict)))
        else:
            for key in self._getMissingColumns_(databaseColumns):
                connection.execute("ALTER TABLE {} ADD COLUMN {} TEXT DEFAULT ''".format(table, self._quote_(key)))
                logging.info("New column {} added to the table {} of the results database".format(key, self._dbTableName_))

    def refresh(self):
        """ Read again all the data from the database. tableNode will contain the columns of the module (in the order in which they were
        declared) followed by the timestamp and the additional comments
        """
        databaseColumns = []
        rows = []
        if os.path.exists(self._dbFilePath_):
            with self._connect_(readOnly=True) as connection:
                databaseColumns = self._getDatabaseColumns_(connection)
                if databaseColumns:
                    rows = connection.execute("SELECT * FROM {} ORDER BY rowid".format(
                        self._quote_(self._dbTableName_))).fetchall()

        positions = dict((name.lower(), i) for i, name in enumerate(databaseColumns))
        keys = set(key.lower() for key in self.columnsDict)

        def getValues(position):
            return ["" if position is None or row[position] is None else str(row[position]) for row in rows]

        self._extraColumnKeys_ = [name for name in databaseColumns if name.lower() not in keys]
        self._extraColumnValues_ = [getValues(positions[name.lower()]) for name in self._extraColumnKeys_]

        table = vtk.vtkTable()
        for key, description in self.columnsDict.items():
            column = vtk.vtkStringArray()
            column.SetName(description)
            for value in getValues(positions.get(key.lower())):
                column.InsertNextValue(value)
            table.AddColumn(column)
        self.tableNode.SetAndObserveTable(table)
        if self.tableNode.GetScene() is None:
            # The scene was closed
            slicer.mrmlScene.AddNode(self.tableNode)

    @property
    def dbFilePath(self):
        """ Path of the file that contains all the data
        :return: Path of the file that contains all the data
        """
        return self._dbFilePath_

    def getOtherDatabaseCopies(self):
        """ Files that may contain copies of the results: the backup of this database and the databases of previous versions
        :return: list of full paths of existing files
        """
        name = os.path.basename(self._dbFilePath_)
        candidates = [self.backupFilePath] + [os.path.join(folder, name) for folder in SlicerUtil.getLegacySettingsDataFolders()]
        return [f for f in candidates
                if os.path.exists(f) and os.path.realpath(f) != os.path.realpath(self._dbFilePath_)]

    def hasColumn(self, columnKeyOrDescription):
        """
        Return True if the column specified is in the list of columnn keys or column descriptions
        :param columnKeyOrDescription:
        :return: Boolean
        """
        return columnKeyOrDescription in self._columnKeys_ or columnKeyOrDescription in self._columnDescriptions_

    def getColumnKey(self, columnKeyOrDescription):
        """
        Get a column key. If columnKeyOrDescription is a column key, just return that value. If it matches to any of
        the column descriptions, return the corresponding column key
        :param columnKeyOrDescription:
        :return: String or None if the column was not found
        """
        for key, value in self.columnsDict.items():
            if columnKeyOrDescription in (key, value):
                return key
        return None

    def insertRow(self, **kwargs):
        """ Save a new row of information in the current db file that stores the data.
        Each entry can contain ColumnKey-Value or ColumnDescription-Value
        :param kwargs: dictionary of values
        :return: 0 = OK; 1=Warning (when there are columns not expected)
        If the row cannot be saved, a CaseReportsStorageError is raised and nothing is stored
        """
        return self.insertRows([kwargs])

    def insertRows(self, rows):
        """ Save several rows in a single transaction: either all of them are saved or none of them is
        :param rows: list of dictionaries (see insertRow)
        :return: see insertRow
        """
        result = 0
        timestamp = time.strftime("%Y/%m/%d %H:%M:%S")
        records = []
        for row in rows:
            record = dict((key, "") for key in self.columnsDict)
            for name, value in row.items():
                key = self.getColumnKey(name)
                if key is None:
                    result = 1
                    if self.showWarningWhenIncompleteColumns:
                        logging.warning("Column {} is not included in the list of columns and therefore it will NOT be saved. "
                                        "Current columns: {}".format(name, self.columnsDict))
                elif value is not None:
                    record[key] = str(value)    # All the values are stored as text
            record[self.TIMESTAMP_COLUMN_KEY] = timestamp
            records.append([record[key] for key in self.columnsDict])

        with self._connect_() as connection:
            databaseColumns = self._getDatabaseColumns_(connection)
            if databaseColumns and self._getMissingColumns_(databaseColumns):
                self._createBackup_(connection)
            connection.execute("BEGIN IMMEDIATE")
            try:
                self._prepareTable_(connection)
                connection.executemany("INSERT INTO {} ({}) VALUES ({})".format(
                    self._quote_(self._dbTableName_),
                    ", ".join(self._quote_(key) for key in self.columnsDict),
                    ", ".join("?" for key in self.columnsDict)), records)
                connection.execute("COMMIT")
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise

        try:
            self.refresh()
        except CaseReportsStorageError as ex:
            # The rows are already stored
            logging.warning("The rows were saved, but the table could not be refreshed. {}".format(ex))
        return result

    def exportCSV(self, filePath):
        """ Export the stored information to a text file in a location chosen by the user. The values are separated by commas in .csv
        files and by tabs in .tsv and .txt files. The columns that are not used by the current version of the
        module are added at the end.
        :param filePath: destination of the file (full path)
        :return: True. An exception is raised if the file cannot be written
        """
        self.refresh()
        columns = [[self.tableNode.GetCellText(row, i) for row in range(self.tableNode.GetNumberOfRows())]
                   for i in range(self.tableNode.GetNumberOfColumns())]
        header = self._columnDescriptions_ + self._extraColumnKeys_
        isTabSeparated = os.path.splitext(filePath)[1].lower() in (".tsv", ".txt")
        with open(filePath, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, delimiter="\t" if isTabSeparated else ",", lineterminator="\n",
                                quoting=csv.QUOTE_MINIMAL if isTabSeparated else csv.QUOTE_ALL)
            writer.writerow(header)
            writer.writerows(zip(*(columns + self._extraColumnValues_)))
        return True

    @staticmethod
    def getColumnKeysNormalized(columnList):
        """
        From a list of column descriptive names, build a dictionary ColumnKey-ColumnDescription, where ColumnDescription
        will contain the provided columnList and ColumnKey will be the normalized (removing non-alphanumeric symbols)
        :param columnList: list of column descriptions
        :return: OrderedDictionary of columnKey-ColumnDescription
        """
        d = OrderedDict()
        for column in columnList:
            key = ""
            for c in column:
                if c.isalnum():
                    key += c
            d[key] = column
        return d

    def getLastRow(self):
        """ Return the last row of data that was stored in the file
        :return: dictionary with the information of a single row
        """
        rows = self.tableNode.GetNumberOfRows()
        if rows == 0:
            # Only header. No data
            return None
        return dict((key, self.tableNode.GetCellText(rows - 1, i)) for i, key in enumerate(self.columnsDict))

    def findLastMatchRow(self, columnName, value):
        """ Go over all the stored rows, from the last one to the first one, until it finds the value "value" in the column "columnName"
        :param columnName: key or description of the column
        :param value:
        :return: list with the values of the row, or None if it is not found
        """
        columnKey = self.getColumnKey(columnName)
        if columnKey is None:
            raise Exception("Column not found: {}".format(columnName))
        colIndex = self._columnKeys_.index(columnKey)
        for i in range(self.tableNode.GetNumberOfRows() - 1, -1, -1):
            if self.tableNode.GetCellText(i, colIndex) == str(value):
                return [self.tableNode.GetCellText(i, c) for c in range(self.tableNode.GetNumberOfColumns())]
        return None     # Not found

    def clear(self):
        """ Remove all the rows of this module from the database. The copies listed by getOtherDatabaseCopies are not modified """
        if os.path.exists(self._dbFilePath_):
            with self._connect_() as connection:
                # Overwrite the removed data, so that they cannot be recovered from the file
                connection.execute("PRAGMA secure_delete = ON")
                if self._getDatabaseColumns_(connection):
                    connection.execute("DELETE FROM {}".format(self._quote_(self._dbTableName_)))
        self.refresh()


class CaseReportsWindow(qt.QWidget):
    """ Class that show a window dialog with a table that will display all the information loaded
    for the state of this module
    """
    def __init__(self, parent):
        """
        Window that display the data
        :param parent: CaseReportsWidget object
        """
        super(CaseReportsWindow, self).__init__()

        self.mainLayout = qt.QVBoxLayout(self)
        self.setLayout(self.mainLayout)
        self.resize(400, 300)

        self.label = qt.QLabel("Data stored in the module: ")
        self.label.setStyleSheet("margin: 10px 0 15px 0")
        self.mainLayout.addWidget(self.label)

        self.tableView = slicer.qMRMLTableView()
        self.tableView.setColumnWidth(0,125)
        self.tableView.setMRMLTableNode(parent.logic.tableNode)
        self.tableView.setSortingEnabled(True)

        self.tableView.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Expanding)
        self.mainLayout.addWidget(self.tableView)

        self.expandRowsButton = ctk.ctkPushButton()
        self.expandRowsButton.text = "Expand rows"
        self.expandRowsButton.toolTip = "Change the height of the rows to show/hide all the multiline data"
        self.expandRowsButton.setFixedWidth(150)
        self.expandRowsButton.setIcon(qt.QIcon("{0}/Reload.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.expandRowsButton.setIconSize(qt.QSize(24, 24))
        self.mainLayout.addWidget(self.expandRowsButton)

        self.exportButton = ctk.ctkPushButton()
        self.exportButton.text = "Export"
        self.exportButton.toolTip = "Export to a CVS file"
        self.exportButton.setFixedWidth(150)
        self.exportButton.setIcon(qt.QIcon("{0}/export-csv.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.exportButton.setIconSize(qt.QSize(24,24))
        self.mainLayout.addWidget(self.exportButton)

        self.removeButton = ctk.ctkPushButton()
        self.removeButton.text = "Clean"
        self.removeButton.setIcon(qt.QIcon("{0}/delete.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.removeButton.setIconSize(qt.QSize(24,24))
        self.removeButton.setFixedWidth(150)
        self.mainLayout.addWidget(self.removeButton)

        self.expandRowsButton.connect('clicked()', parent.onExpandRows)
        self.exportButton.connect('clicked()', parent.onExport)
        self.removeButton.connect('clicked()', parent.onRemoveStoredData)

    def cleanup(self):
        self.tableView.setMRMLTableNode(None)
        self.expandRowsButton.disconnect('clicked()')
        self.exportButton.disconnect('clicked()')
        self.removeButton.disconnect('clicked()')

