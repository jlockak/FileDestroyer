#include "analysis/diskscanner.h"
#include "models/diskmodel.h"
#include "models/queuemodel.h"
#include "widgets/sunburstview.h"
#include "dialogs/filetypesdialog.h"
#include "analysis/duplicatefinder.h"
#include "dialogs/duplicatefilesdialog.h"
#include "analysis/emptydirscanner.h"
#include "dialogs/emptydirectoriesdialog.h"
#include "app/appsettings.h"
#include "dialogs/settingsdialog.h"
#include "dialogs/favoritedialog.h"
#include "updates/updatechecker.h"
#include "dialogs/updateprogressdialog.h"
#include "platform/cleanup.h"
#include "widgets/drivecarddelegate.h"
#include "platform/favoriteprobe.h"
#include "platform/revealpath.h"
#include "app/mainwindow.h"
#include <QAbstractItemModelTester>
#include <QDir>
#include <QFile>
#include <QMimeData>
#include <QTemporaryDir>
#include <QTableView>
#include <QTreeView>
#include <QPushButton>
#include <QCheckBox>
#include <QListView>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLineEdit>
#include <QLabel>
#include <QProgressBar>
#include <QPlainTextEdit>
#include <QPainter>
#include <QDesktopServices>
#include <QUrl>
#include <QSemaphore>
#include <QTimer>
#include <QMessageBox>
#include <QtTest>
#ifdef Q_OS_UNIX
#include <sys/stat.h>
#include <unistd.h>
#endif

class UrlReceiver : public QObject {
    Q_OBJECT
public:
    QUrl lastUrl;
public slots:
    void receive(const QUrl &url) { lastUrl = url; }
};

class NativeTests : public QObject {
    Q_OBJECT
private slots:
    void scanAndQueue();
    void cancellation();
    void linksAndErrors();
    void scanUnreadableFolder();
    void sparseFile();
    void fileCategories();
    void duplicateFiles();
    void automaticDuplicateCheck();
    void emptyDirectories();
    void deleteEmptyDirectoriesFromDialog();
    void settingsMigration();
    void updateChecks();
    void stageUpdate();
    void launchUpdate();
    void cancelUpdateStaging();
    void updateBanner();
    void queueAccounting();
    void cleanupOperations();
    void driveCards();
    void favoriteAvailability();
    void concurrentFavoriteChecks();
    void deepTree();
    void liveScanBatches();
    void mainWindowWorkflow();
    void cleanupFromMainWindow();
    void pruneScanTree();
    void sunburstOther();
    void unaccountedSpace();
    void revealItems();
};

void NativeTests::scanAndQueue()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir dir(fixture.path());
    QVERIFY(dir.mkdir("nested"));
    QFile first(dir.filePath("first.txt"));
    QVERIFY(first.open(QIODevice::WriteOnly));
    QCOMPARE(first.write(QByteArray(16384, 'x')), 16384);
    first.close();
    QFile second(dir.filePath("nested/second.txt"));
    QVERIFY(second.open(QIODevice::WriteOnly));
    QCOMPARE(second.write("12345"), 5);
    second.close();
    std::atomic_bool cancelled{false};
    auto result = scanDirectory(fixture.path(), cancelled);
    QVERIFY(result.root);
    QVERIFY(result.errors.isEmpty());
    auto tree = result.root;
    QCOMPARE(tree->logicalSize, 16389);
    DiskModel model;
    QAbstractItemModelTester diskTester(&model, QAbstractItemModelTester::FailureReportingMode::QtTest);
    model.setTree(tree);
    auto root = model.index(0, 0);
    QCOMPARE(model.rowCount(root), 2);
    QCOMPARE(root.data(DiskRoles::LogicalSize).toULongLong(), 16389);
    auto file = model.index(0, 0, root);
    QCOMPARE(file.data().toString(), QString("first.txt"));
    auto folder = model.index(1, 0, root);
    QCOMPARE(model.index(0, 0, folder).data().toString(), QString("second.txt"));
    QueueModel queue;
    QAbstractItemModelTester queueTester(&queue, QAbstractItemModelTester::FailureReportingMode::QtTest);
    std::unique_ptr<QMimeData> mime(model.mimeData({file}));
    QVERIFY(queue.dropMimeData(mime.get(), Qt::CopyAction, -1, 0, {}));
    QVERIFY(queue.dropMimeData(mime.get(), Qt::CopyAction, -1, 0, {}));
    QCOMPARE(queue.rowCount(), 1);
    QCOMPARE(queue.index(0, 0).data(Qt::UserRole).toString(), first.fileName());
    SunburstView chart;
    chart.resize(500, 500);
    chart.setModel(&model);
    chart.setRootIndex(root);
    chart.show();
    QVERIFY(QTest::qWaitForWindowExposed(&chart));
    auto *tooltip = chart.findChild<QLabel *>("sunburstTooltip");
    QVERIFY(tooltip);
    QTest::mouseMove(&chart, QPoint(185, 160));
    QTRY_VERIFY(tooltip->isVisible());
    QVERIFY(tooltip->text().contains(QStringLiteral("nested")));
    QVERIFY(chart.rect().contains(tooltip->geometry()));
    QTest::mouseMove(&chart, chart.rect().center());
    QTRY_VERIFY(!tooltip->isVisible());
    QSignalSpy activated(&chart, &SunburstView::directoryActivated);
    QTest::mouseClick(&chart, Qt::LeftButton, {}, QPoint(185, 160));
    QCOMPARE(activated.size(), 1);
    QCOMPARE(activated.at(0).at(0).value<QModelIndex>(), folder);
    model.setTree({});
    chart.repaint();
}

void NativeTests::cancellation()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QFile file(fixture.filePath("file"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    file.write("content");
    file.close();
    std::atomic_bool cancelled{true};
    auto result = scanDirectory(fixture.path(), cancelled);
    QVERIFY(!result.root);
}
void NativeTests::linksAndErrors()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QFile file(fixture.filePath("original"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    QCOMPARE(file.write("contents"), 8);
    file.close();
#ifdef Q_OS_UNIX
    QVERIFY(::link(QFile::encodeName(file.fileName()).constData(), QFile::encodeName(fixture.filePath("hardlink")).constData()) == 0);
    QVERIFY(::symlink(QFile::encodeName(file.fileName()).constData(), QFile::encodeName(fixture.filePath("symlink")).constData()) == 0);
#endif
    std::atomic_bool cancelled{false};
    auto result = scanDirectory(fixture.path(), cancelled);
    QVERIFY(result.root);
    QVERIFY(result.errors.isEmpty());
    QCOMPARE(result.root->logicalSize, 8);
    QCOMPARE(result.root->children.size(), size_t(1));
    QCOMPARE(result.categories.value("Other"), result.root->size);
#ifdef Q_OS_UNIX
    struct stat metadata {};
    QVERIFY(::stat(QFile::encodeName(file.fileName()).constData(), &metadata) == 0);
    QCOMPARE(result.root->size, quint64(metadata.st_blocks) * 512);
#endif
    auto missing = scanDirectory(fixture.filePath("missing"), cancelled);
    QVERIFY(!missing.root);
    QVERIFY(!missing.errors.isEmpty());
}
void NativeTests::scanUnreadableFolder()
{
#ifdef Q_OS_UNIX
    if (::geteuid() == 0) QSKIP("Requires an unprivileged scanner.");
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir dir(fixture.path());
    QVERIFY(dir.mkdir("private"));
    QVERIFY(dir.mkdir("home"));
    QFile file(dir.filePath("home/readable"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    QCOMPARE(file.write("contents"), 8);
    file.close();
    const auto deniedPath = QFile::encodeName(dir.filePath("private"));
    QCOMPARE(::chmod(deniedPath.constData(), 0000), 0);
    const std::atomic_bool cancelled{false};
    const auto result = scanDirectory(fixture.path(), cancelled);
    const auto denied = scanDirectory(dir.filePath("private"), cancelled);
    QCOMPARE(::chmod(deniedPath.constData(), 0700), 0);

    QVERIFY(!denied.root);
    QCOMPARE(denied.errorCount, quint64(1));
    QVERIFY(result.root);
    QCOMPARE(result.errorCount, quint64(1));
    QVERIFY(result.errors.first().contains(dir.filePath("private")));
    DiskModel model;
    model.setTree(result.root);
    QVERIFY(model.indexForPath(dir.filePath("private")).data(DiskRoles::Inaccessible).toBool());
    QVERIFY(model.indexForPath(file.fileName()).isValid());
    QCOMPARE(result.root->logicalSize, quint64(8));
#else
    QSKIP("Uses Unix directory permissions.");
#endif
}
void NativeTests::sparseFile()
{
#ifdef Q_OS_UNIX
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QFile file(fixture.filePath("sparse"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    QVERIFY(file.resize(1024 * 1024));
    file.close();
    struct stat metadata {};
    QVERIFY(::stat(QFile::encodeName(file.fileName()).constData(), &metadata) == 0);
    std::atomic_bool cancelled{false};
    auto result = scanDirectory(fixture.path(), cancelled);
    QVERIFY(result.root);
    QCOMPARE(result.root->logicalSize, quint64(1024 * 1024));
    QCOMPARE(result.root->size, quint64(metadata.st_blocks) * 512);
#else
    QSKIP("Allocated-size accounting is currently implemented on Unix.");
#endif
}
void NativeTests::fileCategories()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QFile image(fixture.filePath("photo.PNG"));
    QVERIFY(image.open(QIODevice::WriteOnly));
    QCOMPARE(image.write(QByteArray(16384, 'i')), 16384);
    image.close();
    QFile unknown(fixture.filePath("data.unknown"));
    QVERIFY(unknown.open(QIODevice::WriteOnly));
    QCOMPARE(unknown.write("abc"), 3);
    unknown.close();
    std::atomic_bool cancelled{false};
    auto result = scanDirectory(fixture.path(), cancelled);
    QVERIFY(result.root);
    QCOMPARE(result.categories.size(), 8);
    QCOMPARE(result.categories.value("Image") + result.categories.value("Other"), result.root->size);
    QVERIFY(result.categories.value("Image") > result.categories.value("Other"));
    QCOMPARE(result.categories.value("Document"), 0);
    FileTypesDialog dialog(result.categories);
    auto *table = dialog.findChild<QTableView *>("table");
    QVERIFY(table);
    QCOMPARE(table->model()->rowCount(), 8);
    QCOMPARE(table->model()->index(0, 0).data().toString(), QString("Image"));
    QCOMPARE(table->model()->index(0, 1).data(Qt::UserRole).toULongLong(), result.categories.value("Image"));
    dialog.show();
    QVERIFY(QTest::qWaitForWindowExposed(&dialog));
}
void NativeTests::duplicateFiles()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    const auto writeFile = [&](const QString &name, const QByteArray &data) {
        QFile file(fixture.filePath(name));
        if (!file.open(QIODevice::WriteOnly)) return false;
        return file.write(data) == data.size();
    };
    const QByteArray prefix(4096, 'a');
    QVERIFY(writeFile("first.txt", prefix + "one"));
    QVERIFY(writeFile("second.txt", prefix + "one"));
    QVERIFY(writeFile("third.txt", prefix + "two"));
    QVERIFY(writeFile("removed.txt", prefix + "one"));
    QVERIFY(writeFile("empty-one", {}));
    QVERIFY(writeFile("empty-two", {}));
    std::atomic_bool cancelled{false};
    auto scan = scanDirectory(fixture.path(), cancelled);
    QVERIFY(scan.root);
    QVERIFY(QFile::remove(fixture.filePath("removed.txt")));
    auto result = findDuplicates(scan.root, cancelled);
    QCOMPARE(result.groups.size(), 1);
    QCOMPARE(result.groups.first().files.size(), 2);
    QCOMPARE(result.groups.first().files[0].path, fixture.filePath("first.txt"));
    QCOMPARE(result.groups.first().files[1].path, fixture.filePath("second.txt"));
    QCOMPARE(result.errorCount, 1);
    cancelled.store(true);
    QVERIFY(findDuplicates(scan.root, cancelled).groups.isEmpty());
    cancelled.store(false);
    QueueModel queue;
    DuplicateCheck check;
    QSignalSpy starts(&check, &DuplicateCheck::started);
    DuplicateFilesDialog dialog(scan.root, &queue, nullptr, &check);
    auto *tree = dialog.findChild<QTreeView *>("results");
    auto *queueAll = dialog.findChild<QPushButton *>("queueAll");
    auto *keep = dialog.findChild<QPushButton *>("keepSelected");
    QVERIFY(tree && queueAll && keep);
    dialog.show();
    QTRY_COMPARE(tree->model()->rowCount(), 1);
    QVERIFY(queueAll->isEnabled());
    QTest::mouseClick(queueAll, Qt::LeftButton);
    QCOMPARE(queue.rowCount(), 1);
    QVERIFY(queue.containsPath(fixture.filePath("second.txt")));
    const QModelIndex group = tree->model()->index(0, 0);
    tree->setCurrentIndex(tree->model()->index(1, 0, group));
    QVERIFY(keep->isEnabled());
    QTest::mouseClick(keep, Qt::LeftButton);
    QCOMPARE(queue.rowCount(), 1);
    QVERIFY(queue.containsPath(fixture.filePath("first.txt")));
    QVERIFY(!queue.containsPath(fixture.filePath("second.txt")));
    QVERIFY(check.result());
    queue.clear();
    QVERIFY(writeFile("first.txt", "changed"));
    DuplicateFilesDialog cached(scan.root, &queue, nullptr, &check);
    cached.show();
    QCOMPARE(starts.size(), 1);
    QCOMPARE(cached.findChild<QTreeView *>("results")->model()->rowCount(), 1);
    QTest::mouseClick(cached.findChild<QPushButton *>("queueAll"), Qt::LeftButton);
    QCOMPARE(queue.rowCount(), 0);
    check.prune([&](const QString &path) { return path != fixture.filePath("first.txt"); });
    QVERIFY(check.result()->groups.isEmpty());
    check.start(scan.root);
    check.cancel();
    QTRY_VERIFY(!check.isRunning());
    QVERIFY(!check.result());
}

void NativeTests::automaticDuplicateCheck()
{
    QTemporaryDir fixture;
    QTemporaryDir config;
    QTemporaryDir alternate;
    QVERIFY(fixture.isValid() && config.isValid() && alternate.isValid());
    for (const QString &name : {QStringLiteral("first"), QStringLiteral("second")}) {
        QFile file(fixture.filePath(name));
        QVERIFY(file.open(QIODevice::WriteOnly));
        QCOMPARE(file.write("duplicates"), 10);
    }
    const QByteArray oldAppData = qgetenv("APPDATA");
    qputenv("APPDATA", QFile::encodeName(config.path()));
    {
        AppSettings settings;
        QString error;
        QVERIFY(settings.setValue(QStringLiteral("auto_check_duplicates"), true, error));
        MainWindow window;
        window.show();
        auto *check = window.findChild<DuplicateCheck *>();
        QSignalSpy starts(check, &DuplicateCheck::started);
        auto *drives = window.findChild<QListView *>("drivesView");
        auto *driveModel = qobject_cast<QStandardItemModel *>(drives->model());
        auto *card = new QStandardItem(QStringLiteral("Fixture"));
        card->setData(fixture.path(), DriveRoles::Path);
        driveModel->appendRow(card);
        emit drives->clicked(card->index());
        QTRY_VERIFY(check->result());
        QCOMPARE(check->result()->groups.size(), 1);
        QCOMPARE(starts.size(), 1);
        QVERIFY(!window.findChild<QPushButton *>("cancelDuplicateCheck")->isVisible());
        QVERIFY(window.findChild<QPushButton *>("scanButton")->isEnabled());

        auto *otherCard = new QStandardItem(QStringLiteral("Alternate fixture"));
        otherCard->setData(alternate.path(), DriveRoles::Path);
        driveModel->appendRow(otherCard);
        connect(check, &DuplicateCheck::started, &window, [drives, card] {
            emit drives->clicked(card->index());
        }, Qt::SingleShotConnection);
        emit drives->clicked(otherCard->index());
        QTRY_COMPARE(starts.size(), 3);
        QTRY_VERIFY(check->result());
        QCOMPARE(check->result()->groups.size(), 1);
        QCOMPARE(window.findChild<QTreeView *>("contentsView")->rootIndex().data(DiskRoles::Path).toString(),
                 fixture.path());
    }
    if (oldAppData.isNull()) qunsetenv("APPDATA"); else qputenv("APPDATA", oldAppData);
}

void NativeTests::emptyDirectories()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir dir(fixture.path());
    QVERIFY(dir.mkpath("nested/leaf"));
    QVERIFY(dir.mkpath("filled/empty"));
    QFile file(dir.filePath("filled/data"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    file.close();
#ifdef Q_OS_UNIX
    QVERIFY(dir.mkdir("linked"));
    QVERIFY(::symlink(QFile::encodeName(dir.filePath("nested/leaf")).constData(),
                      QFile::encodeName(dir.filePath("linked/link")).constData()) == 0);
#endif
    std::atomic_bool cancelled{false};
    auto result = scanEmptyDirectories(fixture.path(), cancelled);
    QCOMPARE(result.paths.size(), 3);
    QVERIFY(result.paths.contains(dir.filePath("nested")));
    QVERIFY(result.paths.contains(dir.filePath("nested/leaf")));
    QVERIFY(result.paths.contains(dir.filePath("filled/empty")));
    QVERIFY(!result.paths.contains(dir.filePath("filled")));
    QVERIFY(!result.paths.contains(fixture.path()));
#ifdef Q_OS_UNIX
    QVERIFY(!result.paths.contains(dir.filePath("linked")));
#endif
    auto missing = scanEmptyDirectories(dir.filePath("missing"), cancelled);
    QCOMPARE(missing.errorCount, 1);
    cancelled.store(true);
    QVERIFY(scanEmptyDirectories(fixture.path(), cancelled).paths.isEmpty());
    cancelled.store(false);
    QueueModel queue;
    auto diskScan = scanDirectory(fixture.path(), cancelled);
    auto tree = indexDiskTree(diskScan.root);
    QCOMPARE(tree->emptyFolders.keys(), result.paths);
    EmptyDirectoriesDialog dialog(fixture.path(), &queue, nullptr, &tree->emptyFolders);
    auto *view = dialog.findChild<QListView *>("results");
    auto *selectAll = dialog.findChild<QCheckBox *>("selectAll");
    auto *queueSelected = dialog.findChild<QPushButton *>("queueSelected");
    QVERIFY(view && selectAll && queueSelected);
    dialog.show();
    QCOMPARE(view->model()->rowCount(), 3);
    QVERIFY(selectAll->isEnabled());
    QTest::mouseClick(selectAll, Qt::LeftButton, {}, QPoint(5, selectAll->height() / 2));
    for (int row = 0; row < view->model()->rowCount(); ++row)
        QCOMPARE(view->model()->index(row, 0).data(Qt::CheckStateRole).toInt(), int(Qt::Checked));
    QVERIFY(queueSelected->isEnabled());
    QTest::mouseClick(queueSelected, Qt::LeftButton);
    QCOMPARE(queue.rowCount(), 3);
    QVERIFY(queue.containsPath(dir.filePath("nested/leaf")));
    for (int row = 0; row < queue.rowCount(); ++row)
        QVERIFY(queue.index(row, 0).data(Qt::UserRole + 1).toBool());
}
void NativeTests::settingsMigration()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    const QString path = fixture.filePath("settings.json");
    QFile file(path);
    QVERIFY(file.open(QIODevice::WriteOnly));
    const QByteArray original = R"({"favorites":[{"name":"Offline","path":"/not-mounted","custom":42}],"update_path":"old","extra":{"value":7}})";
    QCOMPARE(file.write(original), original.size());
    file.close();
    AppSettings settings(path);
    QJsonObject object;
    QString error;
    QVERIFY2(settings.read(object, error), qPrintable(error));
    QCOMPARE(object.value("update_path").toString(), QString("old"));
    QVERIFY2(settings.setValue("update_path", "new", error), qPrintable(error));
    QVERIFY2(settings.addFavorite("Added", "/somewhere", error), qPrintable(error));
    QVERIFY2(settings.addFavorite("Duplicate", "/somewhere", error), qPrintable(error));
    QVERIFY2(settings.read(object, error), qPrintable(error));
    QCOMPARE(object.value("favorites").toArray().size(), 2);
    QCOMPARE(object.value("favorites").toArray().at(0).toObject().value("custom").toInt(), 42);
    QCOMPARE(object.value("extra").toObject().value("value").toInt(), 7);
    QVERIFY2(settings.removeFavorite("/somewhere", error), qPrintable(error));
    QVERIFY2(settings.read(object, error), qPrintable(error));
    QCOMPARE(object.value("favorites").toArray().size(), 1);
    QCOMPARE(object.value("update_path").toString(), QString("new"));
    SettingsDialog dialog(object.value("update_path").toString());
    QCOMPARE(dialog.updatePath(), QString("new"));
    FavoriteDialog favorite;
    auto *name = favorite.findChild<QLineEdit *>("nameEdit");
    auto *favoritePath = favorite.findChild<QLineEdit *>("pathEdit");
    QVERIFY(name && favoritePath);
    name->setText("Example"); favoritePath->setText("/not-mounted");
    QCOMPARE(favorite.name(), QString("Example"));
    QCOMPARE(favorite.path(), QString("/not-mounted"));
    QVERIFY(file.open(QIODevice::WriteOnly | QIODevice::Truncate));
    const QByteArray malformed = "{invalid";
    QCOMPARE(file.write(malformed), malformed.size());
    file.close();
    QVERIFY(!settings.setValue("update_path", "overwrite", error));
    QVERIFY(!error.isEmpty());
    QVERIFY(file.open(QIODevice::ReadOnly));
    QCOMPARE(file.readAll(), malformed);
    file.close();
    QVERIFY(file.open(QIODevice::WriteOnly | QIODevice::Truncate));
    file.write(R"({"favorites":"invalid","extra":7})");
    file.close();
    QVERIFY(!settings.addFavorite("New", "/new", error));
    QVERIFY(settings.read(object, error));
    QCOMPARE(object.value("favorites").toString(), QString("invalid"));
    QCOMPARE(object.value("extra").toInt(), 7);
}
void NativeTests::updateChecks()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QVERIFY(!checkUpdate({}, "1.1.30").error.isEmpty());
    QVERIFY(!checkUpdate(fixture.path(), "1.1.30").error.isEmpty());
    const auto writeManifest = [&](const QByteArray &content) {
        QFile manifest(fixture.filePath("update_info.json"));
        if (!manifest.open(QIODevice::WriteOnly | QIODevice::Truncate)) return false;
        return manifest.write(content) == content.size();
    };
    QVERIFY(writeManifest(R"({"latest_version":"1.1.31","update_type":"zip","file":"package.zip"})"));
    auto update = checkUpdate(fixture.path(), "1.1.30");
    QVERIFY(update.error.isEmpty());
    QVERIFY(update.available);
    QCOMPARE(update.latestVersion, QString("1.1.31"));
    QCOMPARE(update.updateType, QString("zip"));
    QCOMPARE(update.file, QString("package.zip"));
    SettingsDialog dialog(fixture.path());
    auto *button = dialog.findChild<QPushButton *>("checkUpdates");
    auto *label = dialog.findChild<QLabel *>("updateStatus");
    QVERIFY(button && label);
    dialog.show();
    QTest::mouseClick(button, Qt::LeftButton);
    QTRY_VERIFY(label->text().contains("1.1.31"));
    QVERIFY(button->isEnabled());
    QVERIFY(writeManifest(R"({"latest_version":"1.1.30"})"));
    update = checkUpdate(fixture.path(), "1.1.30");
    QVERIFY(update.error.isEmpty());
    QVERIFY(!update.available);
    QVERIFY(writeManifest(R"({"latest_version":"1.0.99"})"));
    QVERIFY(!checkUpdate(fixture.path(), "1.1.30").available);
    QVERIFY(writeManifest(R"({"latest_version":"1.2.bad"})"));
    QVERIFY(!checkUpdate(fixture.path(), "1.1.30").error.isEmpty());
    QVERIFY(writeManifest("{broken"));
    QVERIFY(!checkUpdate(fixture.path(), "1.1.30").error.isEmpty());
    QVERIFY(writeManifest("[]"));
    QVERIFY(!checkUpdate(fixture.path(), "1.1.30").error.isEmpty());
}
void NativeTests::queueAccounting()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir dir(fixture.path());
    QVERIFY(dir.mkdir("folder"));
    QFile file(dir.filePath("folder/file"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    QCOMPARE(file.write(QByteArray(8192, 'x')), 8192);
    file.close();
    std::atomic_bool cancelled{false};
    auto result = scanDirectory(fixture.path(), cancelled);
    QVERIFY(result.root);
    QueueModel queue;
    queue.setScanTree(result.root);
    queue.addPath(file.fileName());
    const quint64 fileSize = queue.totalSize();
    QCOMPARE(fileSize, result.root->size);
    queue.addPath(dir.filePath("folder"));
    QCOMPARE(queue.rowCount(), 2);
    QCOMPARE(queue.totalSize(), fileSize);
    queue.addEmptyDirectory(dir.filePath("folder"), captureIdentity(dir.filePath("folder")));
    QCOMPARE(queue.rowCount(), 2);
    QVERIFY(queue.index(1, 0).data(QueueRoles::EmptyOnly).toBool());
    QCOMPARE(queue.totalSize(), fileSize);
    queue.removePath(dir.filePath("folder"));
    queue.removePath(file.fileName());
    QCOMPARE(queue.totalSize(), 0);
    int checks = 0;
    queue.setProtectedConfirmation([&](const QString &) { ++checks; return false; });
    QVERIFY(QueueModel::isProtectedPath(QDir::rootPath()));
    queue.addPath(QDir::rootPath());
    QCOMPARE(checks, 1);
    QCOMPARE(queue.rowCount(), 0);
    queue.setProtectedConfirmation([&](const QString &) { ++checks; return true; });
    queue.addPath(QDir::rootPath());
    QCOMPARE(checks, 2);
    QCOMPARE(queue.rowCount(), 1);
}
void NativeTests::cleanupOperations()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir dir(fixture.path());
    auto create = [&](const QString &path, const QByteArray &contents) {
        QFile file(dir.filePath(path));
        if (!file.open(QIODevice::WriteOnly)) return false;
        return file.write(contents) == contents.size();
    };
    QVERIFY(create("first", "content"));
    const QString first = dir.filePath("first");
    const auto original = captureIdentity(first);
    QVERIFY(!original.isEmpty());
    auto outcome = cleanupTargets({{first, false, original}}, true);
    QCOMPARE(outcome.size(), 1);
    QVERIFY2(outcome.first().error.isEmpty(), qPrintable(outcome.first().error));
    QVERIFY(!QFileInfo::exists(first));
    QVERIFY(create("trashed", "recoverable"));
    const QString trashed = dir.filePath("trashed");
    QVERIFY(dir.mkdir("trash-data"));
    const QByteArray previousData = qgetenv("XDG_DATA_HOME");
    qputenv("XDG_DATA_HOME", QFile::encodeName(dir.filePath("trash-data")));
    outcome = cleanupTargets({{trashed, false, captureIdentity(trashed)}}, false);
    if (previousData.isNull()) qunsetenv("XDG_DATA_HOME");
    else qputenv("XDG_DATA_HOME", previousData);
    QVERIFY2(outcome.first().error.isEmpty(), qPrintable(outcome.first().error));
    QVERIFY(!QFileInfo::exists(trashed));
    QVERIFY(QFileInfo::exists(dir.filePath("trash-data/Trash/files/trashed")));
    QVERIFY(create("changed", "a"));
    const QString changed = dir.filePath("changed");
    const auto changedIdentity = captureIdentity(changed);
    QVERIFY(create("changed", "longer"));
    outcome = cleanupTargets({{changed, false, changedIdentity}}, true);
    QVERIFY(!outcome.first().error.isEmpty());
    QVERIFY(QFileInfo::exists(changed));
    QVERIFY(create("replacement", "old"));
    const QString replacement = dir.filePath("replacement");
    const auto replacementIdentity = captureIdentity(replacement);
    QVERIFY(QFile::rename(replacement, dir.filePath("old-file")));
    QVERIFY(create("replacement", "new"));
    outcome = cleanupTargets({{replacement, false, replacementIdentity}}, true);
    QVERIFY(!outcome.first().error.isEmpty());
    QVERIFY(QFileInfo::exists(replacement));
    QVERIFY(create("scan-stale", "before"));
    std::atomic_bool cancelled{false};
    auto scan = scanDirectory(fixture.path(), cancelled);
    QVERIFY(scan.root);
    QueueModel staleQueue;
    staleQueue.setScanTree(scan.root);
    QVERIFY(create("scan-stale", "after scan"));
    const QString stalePath = dir.filePath("scan-stale");
    staleQueue.addPath(stalePath);
    QCOMPARE(staleQueue.rowCount(), 1);
    outcome = cleanupTargets({{stalePath, false, staleQueue.index(0, 0).data(QueueRoles::Identity).toMap()}}, true);
    QVERIFY(!outcome.first().error.isEmpty());
    QVERIFY(QFileInfo::exists(stalePath));
    QVERIFY(dir.mkpath("empty/child"));
    const QString parent = dir.filePath("empty");
    const QString child = dir.filePath("empty/child");
    const auto parentId = captureIdentity(parent);
    const auto childId = captureIdentity(child);
    QVERIFY(create("empty/child/new", "x"));
    outcome = cleanupTargets({{parent, true, parentId}, {child, true, childId}}, true);
    QCOMPARE(outcome.size(), 2);
    QVERIFY(!outcome[0].error.isEmpty());
    QVERIFY(!outcome[1].error.isEmpty());
    QVERIFY(QFileInfo::exists(dir.filePath("empty/child/new")));
    QVERIFY(QFile::remove(dir.filePath("empty/child/new")));
    outcome = cleanupTargets({{parent, true, parentId}, {child, true, childId}}, true);
    QVERIFY(outcome[0].error.isEmpty());
    QVERIFY(outcome[1].error.isEmpty());
    QVERIFY(!QFileInfo::exists(parent));
    QVERIFY(dir.mkpath("overlap/sub"));
    QVERIFY(create("overlap/sub/file", "value"));
    const QString overlap = dir.filePath("overlap");
    const QString overlapFile = dir.filePath("overlap/sub/file");
    outcome = cleanupTargets({{overlap, false, captureIdentity(overlap)}, {overlapFile, false, captureIdentity(overlapFile)}}, true);
    QCOMPARE(outcome.size(), 2);
    QVERIFY(outcome[0].error.isEmpty());
    QVERIFY(outcome[1].error.isEmpty());
    QVERIFY(!QFileInfo::exists(overlap));
    QVERIFY(dir.mkpath("blocked/sub"));
    QVERIFY(create("blocked/sub/file", "old"));
    const QString blocked = dir.filePath("blocked");
    const QString blockedFile = dir.filePath("blocked/sub/file");
    const auto blockedId = captureIdentity(blockedFile);
    QVERIFY(create("blocked/sub/file", "changed contents"));
    outcome = cleanupTargets({{blocked, false, captureIdentity(blocked)}, {blockedFile, false, blockedId}}, true);
    QVERIFY(!outcome[0].error.isEmpty());
    QVERIFY(!outcome[1].error.isEmpty());
    QVERIFY(QFileInfo::exists(blockedFile));
    QVERIFY(dir.mkdir("trash-empty"));
    const QString trashEmpty = dir.filePath("trash-empty");
    const QVariantMap trashIdentity = captureIdentity(trashEmpty);
    QVERIFY(create("trash-empty/new", "content"));
    outcome = cleanupTargets({{trashEmpty, true, trashIdentity}}, false);
    QVERIFY(!outcome.first().error.isEmpty());
    QVERIFY(QFileInfo::exists(dir.filePath("trash-empty/new")));
    QVERIFY(QFile::remove(dir.filePath("trash-empty/new")));
    qputenv("XDG_DATA_HOME", QFile::encodeName(dir.filePath("trash-data")));
    outcome = cleanupTargets({{trashEmpty, true, trashIdentity}}, false);
    if (previousData.isNull()) qunsetenv("XDG_DATA_HOME");
    else qputenv("XDG_DATA_HOME", previousData);
    QVERIFY2(outcome.first().error.isEmpty(), qPrintable(outcome.first().error));
    QVERIFY(!QFileInfo::exists(trashEmpty));
}
void NativeTests::driveCards()
{
    QListView view;
    view.resize(600, 320);
    QStandardItemModel model;
    auto *drive = new QStandardItem("Test Drive");
    drive->setData("/drive", DriveRoles::Path);
    drive->setData(qint64(1000), DriveRoles::Total);
    drive->setData(qint64(250), DriveRoles::Available);
    model.appendRow(drive);
    view.setModel(&model);
    DriveCardDelegate delegate(view.viewport());
    view.setItemDelegate(&delegate);
    QImage image(270, 135, QImage::Format_ARGB32_Premultiplied);
    image.fill(Qt::transparent);
    QPainter painter(&image);
    QStyleOptionViewItem option;
    option.rect = image.rect();
    delegate.paint(&painter, option, model.index(0, 0));
    painter.end();
    const auto *usage = view.findChild<QLabel *>("usage");
    const auto *capacity = view.findChild<QProgressBar *>("capacity");
    QVERIFY(usage && capacity);
    QCOMPARE(usage->text(), QString("75% Used"));
    QCOMPARE(capacity->value(), 75);
    QVERIFY(!capacity->isHidden());
    QVERIFY(image.pixelColor(10, 10).alpha() > 0);
    drive->setData(true, DriveRoles::Favorite);
    drive->setData(QVariant(), DriveRoles::Total);
    delegate.setDark(false);
    image.fill(Qt::transparent);
    painter.begin(&image);
    delegate.paint(&painter, option, model.index(0, 0));
    painter.end();
    QCOMPARE(usage->text(), QString("Checking…"));
    QVERIFY(capacity->isHidden());
    drive->setData(DriveRoles::Offline, DriveRoles::Status);
    painter.begin(&image);
    delegate.paint(&painter, option, model.index(0, 0));
    painter.end();
    QCOMPARE(usage->text(), QString("Offline"));
    drive->setData(DriveRoles::Online, DriveRoles::Status);
    painter.begin(&image);
    delegate.paint(&painter, option, model.index(0, 0));
    painter.end();
    QCOMPARE(usage->text(), QString("Capacity unavailable"));
}
void NativeTests::favoriteAvailability()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    const auto online = inspectFavorite(fixture.path());
    QVERIFY(online.online);
    QVERIFY(online.total > 0);
    QVERIFY(online.available >= 0);
    const auto offline = inspectFavorite(fixture.filePath("missing"));
    QVERIFY(!offline.online);
    QCOMPARE(offline.total, -1);
    QFile regular(fixture.filePath("file"));
    QVERIFY(regular.open(QIODevice::WriteOnly));
    regular.close();
    QVERIFY(!inspectFavorite(regular.fileName()).online);
    FavoriteProbe probe({fixture.path(), fixture.filePath("missing")});
    QSignalSpy results(&probe, &FavoriteProbe::checked);
    QSignalSpy finished(&probe, &FavoriteProbe::finished);
    probe.run();
    QCOMPARE(results.size(), 2);
    QCOMPARE(results.at(0).at(1).toBool(), true);
    QCOMPARE(results.at(1).at(1).toBool(), false);
    QCOMPARE(finished.size(), 1);
}
void NativeTests::unaccountedSpace()
{
    constexpr quint64 mib = 1024 * 1024;
    auto root = std::make_shared<DiskNode>();
    root->name = QStringLiteral("root");
    root->path = QStringLiteral("/test-root");
    root->directory = true;
    root->size = 100 * mib;
    auto child = std::make_shared<DiskNode>();
    child->name = QStringLiteral("file");
    child->path = QStringLiteral("/test-root/file");
    child->size = 100 * mib;
    root->children.push_back(child);
    addUnaccountedSpace(root, 150 * mib);
    QCOMPARE(root->children.size(), size_t(1));
    QCOMPARE(root->size, 100 * mib);
    addUnaccountedSpace(root, 300 * mib);
    QCOMPARE(root->size, 300 * mib);
    QCOMPARE(root->children.size(), size_t(2));
    QVERIFY(root->children[0]->synthetic);
    QCOMPARE(root->children[0]->size, 200 * mib);
    QVERIFY(root->children[0]->path.isEmpty());
    DiskModel model;
    model.setTree(root);
    const auto rootIndex = model.index(0, 0);
    const auto synthetic = model.index(0, 0, rootIndex);
    QVERIFY(synthetic.data(DiskRoles::Synthetic).toBool());
    QVERIFY(!(model.flags(synthetic) & Qt::ItemIsDragEnabled));
    std::unique_ptr<QMimeData> mime(model.mimeData({synthetic}));
    QVERIFY(!mime->hasFormat(QStringLiteral("application/x-filedestroyer-path")));
    QueueModel queue;
    queue.setScanTree(root);
    QVERIFY(!queue.dropMimeData(mime.get(), Qt::CopyAction, -1, 0, {}));
    QCOMPARE(queue.rowCount(), 0);
    SunburstView chart;
    chart.resize(500, 500);
    chart.setModel(&model);
    chart.setRootIndex(rootIndex);
    chart.show();
    QVERIFY(QTest::qWaitForWindowExposed(&chart));
    QSignalSpy activated(&chart, &SunburstView::directoryActivated);
    QTest::mouseClick(&chart, Qt::LeftButton, {}, QPoint(355, 220));
    QCOMPARE(activated.size(), 0);
}
void NativeTests::revealItems()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QString error;
    QVERIFY(!revealPath(fixture.filePath("missing"), error));
    QVERIFY(!error.isEmpty());
#if !defined(Q_OS_WIN) && !defined(Q_OS_MACOS)
    QFile file(fixture.filePath("file"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    file.close();
    UrlReceiver receiver;
    QDesktopServices::setUrlHandler(QStringLiteral("file"), &receiver, "receive");
    const bool openedFile = revealPath(file.fileName(), error);
    QCOMPARE(receiver.lastUrl.toLocalFile(), fixture.path());
    const bool openedFolder = revealPath(fixture.path(), error);
    QCOMPARE(receiver.lastUrl.toLocalFile(), fixture.path());
    QDesktopServices::unsetUrlHandler(QStringLiteral("file"));
    QVERIFY(openedFile);
    QVERIFY(openedFolder);
#endif
}
void NativeTests::concurrentFavoriteChecks()
{
    auto slowGate = std::make_shared<QSemaphore>();
    auto slowDone = std::make_shared<std::atomic_bool>(false);
    FavoriteProbeController controller(nullptr, [slowGate, slowDone](const QString &path) {
        if (path == QStringLiteral("slow")) {
            slowGate->acquire();
            slowDone->store(true);
        }
        return FavoriteLocation{true, 100, 50};
    });
    QSignalSpy results(&controller, &FavoriteProbeController::checked);
    controller.refresh({QStringLiteral("slow"), QStringLiteral("fast")});
    QTRY_COMPARE(results.size(), 1);
    QCOMPARE(results.first().at(0).toString(), QString("fast"));
    controller.refresh({QStringLiteral("new")});
    QTRY_COMPARE(results.size(), 2);
    QCOMPARE(results.last().at(0).toString(), QString("new"));
    slowGate->release();
    QTRY_VERIFY(slowDone->load());
    QTest::qWait(50);
    QCOMPARE(results.size(), 2);
}
void NativeTests::deepTree()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QString path = fixture.path();
    constexpr int depth = 300;
    for (int i = 0; i < depth; ++i) {
        QVERIFY(QDir(path).mkdir(QStringLiteral("d")));
        path += QStringLiteral("/d");
    }
    for (const auto &name : {QStringLiteral("one"), QStringLiteral("two")}) {
        QFile file(QDir(path).filePath(name));
        QVERIFY(file.open(QIODevice::WriteOnly));
        QCOMPARE(file.write("identical"), 9);
    }
    std::atomic_bool cancelled{false};
    auto result = scanDirectory(fixture.path(), cancelled);
    QVERIFY(result.root);
    QVERIFY(result.errors.isEmpty());
    QCOMPARE(result.root->logicalSize, quint64(18));
    QCOMPARE(result.entriesScanned, quint64(depth + 3));
    auto node = result.root;
    for (int i = 0; i < depth; ++i) {
        QCOMPARE(node->children.size(), size_t(1));
        node = node->children.front();
        QCOMPARE(node->logicalSize, quint64(18));
    }
    QCOMPARE(node->children.size(), size_t(2));
    auto duplicates = findDuplicates(result.root, cancelled);
    QCOMPARE(duplicates.groups.size(), 1);
    QCOMPARE(duplicates.groups.first().files.size(), 2);
    DiskModel model;
    model.setTree(result.root);
    QModelIndex index = model.index(0, 0);
    for (int i = 0; i < depth; ++i) {
        QCOMPARE(model.rowCount(index), 1);
        index = model.index(0, 0, index);
    }
    QCOMPARE(model.rowCount(index), 2);
}
void NativeTests::liveScanBatches()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir dir(fixture.path());
    QVERIFY(dir.mkdir("nested"));
    for (int i = 0; i < 300; ++i) {
        QFile file(dir.filePath(QStringLiteral("nested/file%1").arg(i)));
        QVERIFY(file.open(QIODevice::WriteOnly));
        QCOMPARE(file.write("x"), 1);
    }
    DiskModel model;
    model.beginScan(fixture.path());
    std::atomic_bool cancelled{false};
    int batches = 0;
    auto result = scanDirectory(fixture.path(), cancelled, {}, [&](const QList<ScanNodeUpdate> &batch) {
        ++batches;
        model.appendScanBatch(batch);
    });
    QVERIFY(batches >= 2);
    const auto root = model.indexForPath(fixture.path());
    const auto nested = model.indexForPath(dir.filePath("nested"));
    QVERIFY(root.isValid());
    QVERIFY(nested.isValid());
    QCOMPARE(model.rowCount(nested), 300);
    QCOMPARE(root.data(DiskRoles::Size).toULongLong(), result.root->size);
    QCOMPARE(nested.data(DiskRoles::LogicalSize).toULongLong(), quint64(300));
    model.setTree(result.root);
    QVERIFY(model.indexForPath(dir.filePath("nested")).isValid());
}
void NativeTests::mainWindowWorkflow()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir root(fixture.path());
    QVERIFY(root.mkdir("folder"));
    const QString longFolder = QString(180, QLatin1Char('a'));
    QVERIFY(root.mkdir(longFolder));
    QFile file(root.filePath("file.txt"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    QCOMPARE(file.write("content"), 7);
    file.close();
    const QByteArray oldAppData = qgetenv("APPDATA");
    qputenv("APPDATA", QFile::encodeName(root.filePath("configuration")));
    {
        MainWindow window;
        window.show();
        auto *drives = window.findChild<QListView *>("drivesView");
        auto *contents = window.findChild<QTreeView *>("contentsView");
        auto *status = window.findChild<QLabel *>("statusLabel");
        auto *queue = window.findChild<QListView *>("queueView");
        auto *queueButton = window.findChild<QPushButton *>("queueContentsButton");
        auto *home = window.findChild<QPushButton *>("homeButton");
        QVERIFY(drives && contents && status && queue && queueButton && home);
        auto *model = qobject_cast<QStandardItemModel *>(drives->model());
        QVERIFY(model);
        auto *entry = new QStandardItem(QStringLiteral("Fixture"));
        entry->setData(fixture.path(), DriveRoles::Path);
        model->appendRow(entry);
        const QModelIndex card = model->index(model->rowCount() - 1, 0);
        drives->scrollTo(card);
        QTRY_VERIFY(drives->visualRect(card).isValid());
        QTest::mouseClick(drives->viewport(), Qt::LeftButton, {}, drives->visualRect(card).center());
        QTRY_VERIFY_WITH_TIMEOUT(status->text().contains(QStringLiteral("Scan complete")), 5000);
        const QModelIndex directoryRoot = contents->rootIndex();
        QVERIFY(directoryRoot.isValid());
        auto *breadcrumb = window.findChild<QFrame *>("breadcrumb");
        auto *pathLabel = window.findChild<QLabel *>("pathLabel");
        auto *up = window.findChild<QPushButton *>("upButton");
        QVERIFY(breadcrumb && pathLabel && up);
        QCOMPARE(pathLabel->text(), fixture.path());
        const int rootWidth = breadcrumb->width();
        QModelIndex fileIndex;
        QModelIndex folderIndex;
        QModelIndex longFolderIndex;
        for (int row = 0; row < contents->model()->rowCount(directoryRoot); ++row) {
            const auto item = contents->model()->index(row, 0, directoryRoot);
            if (item.data(DiskRoles::Path).toString() == file.fileName()) fileIndex = item;
            if (item.data(DiskRoles::Path).toString() == root.filePath("folder")) folderIndex = item;
            if (item.data(DiskRoles::Path).toString() == root.filePath(longFolder)) longFolderIndex = item;
        }
        QVERIFY(folderIndex.isValid());
        QVERIFY(longFolderIndex.isValid());
        QTest::mouseClick(contents->viewport(), Qt::LeftButton, {}, contents->visualRect(folderIndex).center());
        QTRY_COMPARE(pathLabel->text(), root.filePath("folder"));
        QTRY_VERIFY(breadcrumb->width() > rootWidth);
        QTest::mouseClick(up, Qt::LeftButton);
        QTRY_COMPARE(pathLabel->text(), fixture.path());
        QTRY_COMPARE(breadcrumb->width(), rootWidth);
        QTest::mouseClick(contents->viewport(), Qt::LeftButton, {}, contents->visualRect(longFolderIndex).center());
        QTRY_VERIFY(pathLabel->text().contains(QChar(0x2026)));
        QCOMPARE(pathLabel->toolTip(), root.filePath(longFolder));
        QTest::mouseClick(up, Qt::LeftButton);
        QTRY_COMPARE(breadcrumb->width(), rootWidth);
        QVERIFY(fileIndex.isValid());
        contents->setCurrentIndex(fileIndex);
        QVERIFY(queueButton->isEnabled());
        QTest::mouseClick(queueButton, Qt::LeftButton);
        QCOMPARE(queue->model()->rowCount(), 1);
        QTest::mouseClick(home, Qt::LeftButton);
        QVERIFY(!contents->isVisible());
        QVERIFY(status->isVisible());
        const QString completedStatus = status->text();
        auto *cardModel = qobject_cast<QStandardItemModel *>(drives->model());
        auto *nextEntry = new QStandardItem(QStringLiteral("Fixture"));
        nextEntry->setData(fixture.path(), DriveRoles::Path);
        cardModel->appendRow(nextEntry);
        const QModelIndex nextCard = cardModel->index(cardModel->rowCount() - 1, 0);
        drives->scrollTo(nextCard);
        QTRY_VERIFY(drives->visualRect(nextCard).isValid());
        QTest::mouseClick(drives->viewport(), Qt::LeftButton, {}, drives->visualRect(nextCard).center());
        QCOMPARE(contents->rootIndex(), directoryRoot);
        QCOMPARE(status->text(), completedStatus);
        QCOMPARE(queue->model()->rowCount(), 1);
        QTest::mouseClick(home, Qt::LeftButton);

        auto *differentEntry = new QStandardItem(QStringLiteral("Nested fixture"));
        differentEntry->setData(root.filePath("folder"), DriveRoles::Path);
        cardModel->appendRow(differentEntry);
        const auto differentCard = cardModel->index(cardModel->rowCount() - 1, 0);
        drives->scrollTo(differentCard);
        QTRY_VERIFY(drives->visualRect(differentCard).isValid());
        QTest::mouseClick(drives->viewport(), Qt::LeftButton, {}, drives->visualRect(differentCard).center());
        QTest::mouseClick(home, Qt::LeftButton);
        auto *scanButton = window.findChild<QPushButton *>("scanButton");
        auto *cancelButton = window.findChild<QPushButton *>("cancelButton");
        QVERIFY(scanButton && cancelButton);
        QVERIFY(scanButton->isVisible());
        QVERIFY(!cancelButton->isVisible());
        QTRY_VERIFY_WITH_TIMEOUT(scanButton->isEnabled(), 5000);
        QVERIFY(!contents->isVisible());
        QCOMPARE(queue->model()->rowCount(), 1);

        auto *errorButton = window.findChild<QPushButton *>("errorNotification");
        auto *errorLog = window.findChild<QPlainTextEdit *>("errorLog");
        auto *closeErrorPanel = window.findChild<QPushButton *>("closeErrorPanel");
        QVERIFY(errorButton && errorLog && closeErrorPanel);
        QVERIFY(!errorButton->isVisible());
        QVERIFY(!errorLog->isVisible());

        const QString missingPath = root.filePath("missing-directory");
        auto *missingEntry = new QStandardItem(QStringLiteral("Missing directory"));
        missingEntry->setData(missingPath, DriveRoles::Path);
        cardModel->appendRow(missingEntry);
        const auto missingCard = cardModel->index(cardModel->rowCount() - 1, 0);
        drives->scrollTo(missingCard);
        QTRY_VERIFY(drives->visualRect(missingCard).isValid());
        QTest::mouseClick(drives->viewport(), Qt::LeftButton, {}, drives->visualRect(missingCard).center());
        QTRY_VERIFY(errorButton->isVisible());
        QVERIFY(status->toolTip().isEmpty());
        QTest::mouseClick(errorButton, Qt::LeftButton);
        QVERIFY(errorLog->isVisible());
        QVERIFY(errorLog->isReadOnly());
        QVERIFY(errorLog->toPlainText().contains(QStringLiteral("missing-directory")));
        QTest::mouseClick(closeErrorPanel, Qt::LeftButton);
        QVERIFY(!errorLog->isVisible());
        QVERIFY(!errorButton->isChecked());
        QTest::mouseClick(errorButton, Qt::LeftButton);
        QVERIFY(errorLog->isVisible());
        QTRY_VERIFY(scanButton->isEnabled());
        QTest::mouseClick(home, Qt::LeftButton);
        QVERIFY(status->isVisible());
        QCOMPARE(errorButton->width(), errorButton->sizeHint().width());
        auto *retryEntry = new QStandardItem(QStringLiteral("Fixture"));
        retryEntry->setData(root.filePath("folder"), DriveRoles::Path);
        cardModel->appendRow(retryEntry);
        const auto retryCard = cardModel->index(cardModel->rowCount() - 1, 0);
        drives->scrollTo(retryCard);
        QTRY_VERIFY(drives->visualRect(retryCard).isValid());
        QTest::mouseClick(drives->viewport(), Qt::LeftButton, {}, drives->visualRect(retryCard).center());
        QVERIFY(errorLog->toPlainText().isEmpty());
        QVERIFY(!errorLog->isVisible());
        QVERIFY(!errorButton->isVisible());
        QTRY_VERIFY_WITH_TIMEOUT(status->text().contains(QStringLiteral("Scan complete")), 5000);

        auto *queueModel = qobject_cast<QueueModel *>(queue->model());
        QVERIFY(queueModel);
        QTRY_VERIFY(scanButton->isEnabled());
        queueModel->addPath(file.fileName());
        queueModel->addPath(root.filePath("folder"));
        QCOMPARE(queueModel->rowCount(), 2);
        queue->doItemsLayout();
        const QRect secondRow = queue->visualRect(queueModel->index(1, 0));
        QVERIFY(secondRow.width() > 200);
        QTest::mouseClick(queue->viewport(), Qt::LeftButton, {}, QPoint(secondRow.right() - 22, secondRow.center().y()));
        QCOMPARE(queueModel->rowCount(), 1);
        QCOMPARE(queueModel->index(0, 0).data(QueueRoles::Path).toString(), file.fileName());
    }
    if (oldAppData.isNull()) qunsetenv("APPDATA"); else qputenv("APPDATA", oldAppData);
}
void NativeTests::deleteEmptyDirectoriesFromDialog()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir dir(fixture.path());
    QVERIFY(dir.mkpath("parent/child"));
    QueueModel queue;
    EmptyDirectoriesDialog dialog(fixture.path(), &queue);
    auto *view = dialog.findChild<QListView *>("results");
    auto *selectAll = dialog.findChild<QCheckBox *>("selectAll");
    auto *deleteButton = dialog.findChild<QPushButton *>("deleteSelected");
    auto *rescan = dialog.findChild<QPushButton *>("scanAgain");
    QVERIFY(view && selectAll && deleteButton && rescan);
    dialog.show();
    QTRY_COMPARE(view->model()->rowCount(), 2);
    QTRY_VERIFY(rescan->isEnabled());
    QTest::mouseClick(selectAll, Qt::LeftButton, {}, QPoint(5, selectAll->height() / 2));
    QVERIFY(deleteButton->isEnabled());
    QTimer::singleShot(0, [] {
        if (auto *message = qobject_cast<QMessageBox *>(QApplication::activeModalWidget()))
            message->button(QMessageBox::Yes)->click();
    });
    QTest::mouseClick(deleteButton, Qt::LeftButton);
    QTRY_VERIFY(dialog.filesRemoved());
    QTRY_VERIFY(rescan->isEnabled());
    QVERIFY(!QFileInfo::exists(dir.filePath("parent")));
    QCOMPARE(view->model()->rowCount(), 0);
}
void NativeTests::stageUpdate()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QFile installer(fixture.filePath("installer.bin"));
    QVERIFY(installer.open(QIODevice::WriteOnly));
    QCOMPARE(installer.write("installer contents"), 18);
    installer.close();
    UpdateCheckResult update;
    update.available = true;
    update.updateType = QStringLiteral("installer");
    update.target = QStringLiteral("qt");
    update.file = QStringLiteral("installer.bin");
    auto staged = stageInstaller(fixture.path(), update);
    QVERIFY2(staged.error.isEmpty(), qPrintable(staged.error));
    QFile copied(staged.path);
    QVERIFY(copied.open(QIODevice::ReadOnly));
    QCOMPARE(copied.readAll(), QByteArray("installer contents"));
    copied.close();
#ifndef Q_OS_WIN
    QVERIFY(QFileInfo(staged.path).permissions() & QFileDevice::ExeOwner);
#endif
    QVERIFY(QDir(QFileInfo(staged.path).absolutePath()).removeRecursively());
    update.file = QStringLiteral("../outside");
    QVERIFY(!stageInstaller(fixture.path(), update).error.isEmpty());
    update.file = QStringLiteral("installer.bin");
    update.updateType = QStringLiteral("zip");
    QVERIFY(!stageInstaller(fixture.path(), update).error.isEmpty());
    update.updateType = QStringLiteral("installer");
    update.target.clear();
    QVERIFY(!stageInstaller(fixture.path(), update).error.isEmpty());
    update.target = QStringLiteral("qt");
    update.available = false;
    QVERIFY(!stageInstaller(fixture.path(), update).error.isEmpty());
}
void NativeTests::updateBanner()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir root(fixture.path());
    QVERIFY(root.mkdir("updates"));
    QFile manifest(root.filePath("updates/update_info.json"));
    QVERIFY(manifest.open(QIODevice::WriteOnly));
    manifest.write(R"({"latest_version":"1.1.31","update_type":"installer","target":"qt","file":"setup.exe"})");
    manifest.close();
    const QByteArray oldAppData = qgetenv("APPDATA");
    qputenv("APPDATA", QFile::encodeName(root.filePath("config")));
    AppSettings settings;
    QString error;
    QVERIFY2(settings.setValue(QStringLiteral("update_path"), root.filePath("updates"), error), qPrintable(error));
    {
        MainWindow window;
        window.show();
        auto *banner = window.findChild<QFrame *>("updateBanner");
        auto *label = window.findChild<QLabel *>("updateBannerText");
        auto *install = window.findChild<QPushButton *>("installUpdate");
        QVERIFY(banner && label && install);
        QTRY_VERIFY(banner->isVisible());
        QVERIFY(label->text().contains(QStringLiteral("1.1.31")));
        QVERIFY(install->isEnabled());
    }
    if (oldAppData.isNull()) qunsetenv("APPDATA"); else qputenv("APPDATA", oldAppData);
}
void NativeTests::cleanupFromMainWindow()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir root(fixture.path());
    QFile file(root.filePath("delete-me.txt"));
    QVERIFY(file.open(QIODevice::WriteOnly));
    QCOMPARE(file.write("test"), 4);
    file.close();
    const QByteArray oldAppData = qgetenv("APPDATA");
    qputenv("APPDATA", QFile::encodeName(root.filePath("configuration")));
    {
        MainWindow window;
        window.show();
        auto *drives = window.findChild<QListView *>("drivesView");
        auto *contents = window.findChild<QTreeView *>("contentsView");
        auto *status = window.findChild<QLabel *>("statusLabel");
        auto *queue = window.findChild<QListView *>("queueView");
        auto *queueButton = window.findChild<QPushButton *>("queueContentsButton");
        auto *deleteButton = window.findChild<QPushButton *>("deleteButton");
        QVERIFY(drives && contents && status && queue && queueButton && deleteButton);
        auto *model = qobject_cast<QStandardItemModel *>(drives->model());
        auto *entry = new QStandardItem(QStringLiteral("Fixture"));
        entry->setData(fixture.path(), DriveRoles::Path);
        model->appendRow(entry);
        const QModelIndex card = model->index(model->rowCount() - 1, 0);
        drives->scrollTo(card);
        QTRY_VERIFY(drives->visualRect(card).isValid());
        QTest::mouseClick(drives->viewport(), Qt::LeftButton, {}, drives->visualRect(card).center());
        QTRY_VERIFY_WITH_TIMEOUT(status->text().contains(QStringLiteral("Scan complete")), 5000);
        const QPersistentModelIndex originalRoot(contents->rootIndex());
        QFile addedAfterScan(root.filePath("added-after-scan.txt"));
        QVERIFY(addedAfterScan.open(QIODevice::WriteOnly));
        addedAfterScan.close();
        const QModelIndex item = contents->model()->index(0, 0, contents->rootIndex());
        QCOMPARE(item.data(DiskRoles::Path).toString(), file.fileName());
        contents->setCurrentIndex(item);
        QTest::mouseClick(queueButton, Qt::LeftButton);
        QCOMPARE(queue->model()->rowCount(), 1);
        QVERIFY(deleteButton->isEnabled());
        QTimer::singleShot(0, [] {
            if (auto *message = qobject_cast<QMessageBox *>(QApplication::activeModalWidget()))
                message->button(QMessageBox::Yes)->click();
        });
        QTest::mouseClick(deleteButton, Qt::LeftButton);
        QTRY_VERIFY_WITH_TIMEOUT(!QFileInfo::exists(file.fileName()), 5000);
        QTRY_COMPARE_WITH_TIMEOUT(queue->model()->rowCount(), 0, 5000);
        QTRY_VERIFY_WITH_TIMEOUT(status->text().contains(QStringLiteral("Deleted")), 5000);
        QVERIFY(originalRoot.isValid());
        QCOMPARE(contents->rootIndex(), QModelIndex(originalRoot));
        QCOMPARE(contents->model()->rowCount(contents->rootIndex()), 0);
        QCOMPARE(contents->rootIndex().data(DiskRoles::LogicalSize).toULongLong(), quint64(0));
        QVERIFY(QFileInfo::exists(addedAfterScan.fileName()));
    }
    if (oldAppData.isNull()) qunsetenv("APPDATA"); else qputenv("APPDATA", oldAppData);
}

void NativeTests::sunburstOther()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir root(fixture.path());
    QVERIFY(root.mkdir("small-one"));
    QVERIFY(root.mkdir("small-two"));
    for (const QString &name : {QStringLiteral("large.bin"), QStringLiteral("small-one/one.txt"),
                                QStringLiteral("small-two/two.txt")}) {
        QFile file(root.filePath(name));
        QVERIFY(file.open(QIODevice::WriteOnly));
        QByteArray bytes(name == QStringLiteral("large.bin") ? 512 * 1024 : 4096, Qt::Uninitialized);
        QRandomGenerator random(44);
        for (auto &byte : bytes) byte = static_cast<char>(random.generate());
        QCOMPARE(file.write(bytes), bytes.size());
    }
    QTemporaryDir config;
    QVERIFY(config.isValid());
    const QByteArray oldAppData = qgetenv("APPDATA");
    qputenv("APPDATA", QFile::encodeName(config.path()));
    {
        MainWindow window;
        window.show();
        auto *drives = window.findChild<QListView *>("drivesView");
        auto *driveModel = qobject_cast<QStandardItemModel *>(drives->model());
        auto *entry = new QStandardItem(QStringLiteral("Fixture"));
        entry->setData(fixture.path(), DriveRoles::Path);
        driveModel->appendRow(entry);
        emit drives->clicked(entry->index());
        auto *status = window.findChild<QLabel *>("statusLabel");
        QTRY_VERIFY(status->text().contains(QStringLiteral("Scan complete")));
        auto *chart = window.findChild<SunburstView *>("chart");
        auto *contents = window.findChild<QTreeView *>("contentsView");
        auto *title = window.findChild<QLabel *>("contentsTitle");
        auto *up = window.findChild<QPushButton *>("upButton");
        chart->repaint();
        const QPoint center = chart->rect().center();
        const double radius = qMin(chart->width(), chart->height()) * .225;
        QTest::mouseClick(chart, Qt::LeftButton, {}, center + QPoint(qRound(-.045 * radius), qRound(-radius)));
        QCOMPARE(title->text(), QStringLiteral("Other"));
        QCOMPARE(contents->model()->rowCount(contents->rootIndex()), 2);
        const auto first = contents->model()->index(0, 0, contents->rootIndex());
        QCOMPARE(first.data().toString(), QStringLiteral("small-one"));
        QTest::mouseClick(contents->viewport(), Qt::LeftButton, {}, contents->visualRect(first).center());
        QCOMPARE(title->text(), QStringLiteral("small-one"));
        QTest::mouseClick(up, Qt::LeftButton);
        QCOMPARE(title->text(), QStringLiteral("Other"));
        QTest::mouseClick(up, Qt::LeftButton);
        QCOMPARE(contents->model()->rowCount(contents->rootIndex()), 3);
    }
    if (oldAppData.isNull()) qunsetenv("APPDATA"); else qputenv("APPDATA", oldAppData);
}

void NativeTests::pruneScanTree()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QDir dir(fixture.path());
    QVERIFY(dir.mkdir("folder"));
    for (const QString &name : {QStringLiteral("folder/large.txt"), QStringLiteral("remaining.txt")}) {
        QFile file(dir.filePath(name));
        QVERIFY(file.open(QIODevice::WriteOnly));
        const auto size = name.startsWith("folder/") ? 16384 : 4096;
        QCOMPARE(file.write(QByteArray(size, 'x')), size);
    }
    const std::atomic_bool cancelled = false;
    auto result = scanDirectory(fixture.path(), cancelled);
    QVERIFY(result.root);
    DiskModel model;
    const auto tree = indexDiskTree(result.root);
    model.setSnapshot(tree);
    QAbstractItemModelTester tester(&model, QAbstractItemModelTester::FailureReportingMode::QtTest);
    const QPersistentModelIndex folder(model.indexForPath(dir.filePath("folder")));
    const QPersistentModelIndex keptFile(model.indexForPath(dir.filePath("remaining.txt")));
    const auto fileSize = keptFile.data(DiskRoles::Size).toULongLong();
    const auto removedPath = dir.filePath("folder/large.txt");
    QVERIFY(model.indexForPath(removedPath).isValid());
    QVERIFY(model.removePaths({removedPath}, result.categories));
    QVERIFY(!model.indexForPath(removedPath).isValid());
    QCOMPARE(folder.data(DiskRoles::Size).toULongLong(), quint64(0));
    QCOMPARE(result.root->size, fileSize);
    QCOMPARE(result.root->logicalSize, quint64(4096));
    QCOMPARE(result.categories.value("Document"), fileSize);
    QVERIFY(tree->emptyFolders.contains(dir.filePath("folder")));
    if (fileSize > 0) QCOMPARE(keptFile.row(), 0);
    QVERIFY(model.removePaths({dir.filePath("folder")}, result.categories));
    QVERIFY(!folder.isValid());
    QVERIFY(tree->emptyFolders.isEmpty());
    QVERIFY(keptFile.isValid());
}
void NativeTests::launchUpdate()
{
#ifdef Q_OS_UNIX
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    const QString marker = fixture.filePath(QStringLiteral("launched"));
    QFile script(fixture.filePath(QStringLiteral("installer.sh")));
    QVERIFY(script.open(QIODevice::WriteOnly));
    const QByteArray content = QByteArray("#!/bin/sh\nprintf done > '") + QFile::encodeName(marker) + "'\n";
    QCOMPARE(script.write(content), content.size());
    script.close();
    QVERIFY(script.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner));
    QString error;
    QVERIFY2(launchInstaller(script.fileName(), fixture.path(), error), qPrintable(error));
    QTRY_VERIFY_WITH_TIMEOUT(QFileInfo::exists(marker), 5000);
    QFile output(marker);
    QVERIFY(output.open(QIODevice::ReadOnly));
    QCOMPARE(output.readAll(), QByteArray("done"));
#else
    QSKIP("The installer launch fixture uses a Unix shell.");
#endif
}
void NativeTests::cancelUpdateStaging()
{
    QTemporaryDir fixture;
    QVERIFY(fixture.isValid());
    QFile installer(fixture.filePath("large.bin"));
    QVERIFY(installer.open(QIODevice::WriteOnly));
    const QByteArray content(1024 * 1024, 'x');
    QCOMPARE(installer.write(content), content.size());
    installer.close();
    UpdateCheckResult update;
    update.available = true;
    update.updateType = QStringLiteral("installer");
    update.target = QStringLiteral("qt");
    update.file = QStringLiteral("large.bin");
    const QStringList before = QDir(QDir::tempPath()).entryList({QStringLiteral("FileDestroyer-update-*")}, QDir::Dirs | QDir::NoDotAndDotDot);
    std::atomic_bool cancelled{false};
    auto staged = stageInstaller(fixture.path(), update, &cancelled, [&](qint64 copied, qint64 total) {
        QVERIFY(copied > 0);
        QCOMPARE(total, qint64(content.size()));
        cancelled.store(true);
    });
    QVERIFY(staged.path.isEmpty());
    QVERIFY(!staged.error.isEmpty());
    const QStringList after = QDir(QDir::tempPath()).entryList({QStringLiteral("FileDestroyer-update-*")}, QDir::Dirs | QDir::NoDotAndDotDot);
    QCOMPARE(after, before);
    bool modified = false;
    staged = stageInstaller(fixture.path(), update, nullptr, [&](qint64, qint64) {
        if (modified) return;
        QFile changing(installer.fileName());
        QVERIFY(changing.open(QIODevice::Append));
        QCOMPARE(changing.write("changed"), 7);
        changing.close();
        modified = true;
    });
    QVERIFY(modified);
    QVERIFY(staged.path.isEmpty());
    QVERIFY(!staged.error.isEmpty());
    UpdateProgressDialog dialog(fixture.path(), update);
    QCOMPARE(dialog.exec(), int(QDialog::Accepted));
    QVERIFY(QFileInfo::exists(dialog.stagedPath()));
    QVERIFY(QDir(QFileInfo(dialog.stagedPath()).absolutePath()).removeRecursively());
}
QTEST_MAIN(NativeTests)
#include "native_tests.moc"
