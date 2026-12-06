#include "queuemodel.h"
#include "diskmodel.h"
#include "platform/cleanup.h"
#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QMimeData>

namespace {
QString normalizedPath(const QString &path)
{
    return QDir::cleanPath(QFileInfo(path).absoluteFilePath());
}
bool isWithin(const QString &path, const QString &parent)
{
#ifdef Q_OS_WIN
    constexpr Qt::CaseSensitivity sensitivity = Qt::CaseInsensitive;
#else
    constexpr Qt::CaseSensitivity sensitivity = Qt::CaseSensitive;
#endif
    const QString prefix = parent.endsWith(QLatin1Char('/')) ? parent : parent + QLatin1Char('/');
    return path.compare(parent, sensitivity) == 0 || path.startsWith(prefix, sensitivity);
}
}
QueueModel::QueueModel(QObject *parent) : QStandardItemModel(parent) {}
QStringList QueueModel::mimeTypes() const { return {QStringLiteral("application/x-filedestroyer-path")}; }
Qt::DropActions QueueModel::supportedDropActions() const { return Qt::CopyAction; }
Qt::ItemFlags QueueModel::flags(const QModelIndex &index) const
{
    auto result = QStandardItemModel::flags(index);
    return index.isValid() ? (result & ~Qt::ItemIsDropEnabled & ~Qt::ItemIsEditable) : (result | Qt::ItemIsDropEnabled);
}
bool QueueModel::dropMimeData(const QMimeData *data, Qt::DropAction action, int, int, const QModelIndex &)
{
    if (action == Qt::IgnoreAction) return true;
    if (!data->hasFormat(mimeTypes().first())) return false;
    const QString path = QString::fromUtf8(data->data(mimeTypes().first()));
    addPath(path);
    return containsPath(path);
}
void QueueModel::setProtectedConfirmation(const std::function<bool(const QString &)> &confirm) { confirmProtected_ = confirm; }
bool QueueModel::isProtectedPath(const QString &path)
{
    if (path.isEmpty()) return false;
    const QString normalized = normalizedPath(path);
    if (QDir(normalized).isRoot()) return true;
    QStringList protectedPaths;
#ifdef Q_OS_WIN
    for (const char *key : {"SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"}) {
        const QString value = qEnvironmentVariable(key);
        if (!value.isEmpty()) protectedPaths.append(normalizedPath(value));
    }
#else
    protectedPaths = {QStringLiteral("/bin"), QStringLiteral("/sbin"), QStringLiteral("/usr"),
                      QStringLiteral("/System"), QStringLiteral("/Library")};
#endif
    const QString appDir = QCoreApplication::applicationDirPath();
    if (!appDir.isEmpty()) protectedPaths.append(normalizedPath(appDir));
    const QString canonical = QFileInfo(normalized).canonicalFilePath();
    for (const QString &parent : protectedPaths) {
        if (isWithin(normalized, parent)) return true;
        if (!canonical.isEmpty() && isWithin(QDir::cleanPath(canonical), parent)) return true;
    }
    return false;
}
void QueueModel::setScanTree(const std::shared_ptr<DiskNode> &root)
{
    setScanSnapshot(indexDiskTree(root));
}
void QueueModel::setScanSnapshot(std::shared_ptr<const DiskTree> tree)
{
    tree_ = std::move(tree);
}
void QueueModel::refreshSizes()
{
    if (!tree_) return;
    for (int row = 0; row < rowCount(); ++row) {
        auto *entry = item(row);
        if (entry->data(QueueRoles::EmptyOnly).toBool()) continue;
        const auto *node = tree_->find(entry->data(QueueRoles::Path).toString());
        if (node && node->size != entry->data(QueueRoles::Size).toULongLong())
            entry->setData(QVariant::fromValue(node->size), QueueRoles::Size);
    }
}
void QueueModel::addEntry(const QString &path, bool emptyOnly, const QVariantMap &identity)
{
    if (path.isEmpty()) return;
    const QString normalized = normalizedPath(path);
    if (containsPath(normalized)) {
        if (emptyOnly) {
            for (int row = 0; row < rowCount(); ++row) {
                auto *entry = item(row);
                const auto stored = entry->data(QueueRoles::Path).toString();
                if (isWithin(normalized, stored) && isWithin(stored, normalized)) {
                    entry->setData(true, QueueRoles::EmptyOnly);
                    entry->setData(identity, QueueRoles::Identity);
                    entry->setData(QVariant::fromValue(quint64(0)), QueueRoles::Size);
                    break;
                }
            }
        }
        return;
    }
    if (isProtectedPath(normalized) && (!confirmProtected_ || !confirmProtected_(normalized))) return;
    auto *entry = new QStandardItem(QFileInfo(normalized).fileName());
    if (entry->text().isEmpty()) entry->setText(normalized);
    entry->setToolTip(normalized);
    entry->setData(normalized, QueueRoles::Path);
    entry->setData(emptyOnly, QueueRoles::EmptyOnly);
    const auto *node = tree_ ? tree_->find(normalized) : nullptr;
    entry->setData(emptyOnly ? identity : node ? node->identity : captureIdentity(normalized), QueueRoles::Identity);
    entry->setData(QVariant::fromValue(!emptyOnly && node ? node->size : quint64(0)), QueueRoles::Size);
    appendRow(entry);
}
void QueueModel::addPath(const QString &path) { addEntry(path, false); }
void QueueModel::addEmptyDirectory(const QString &path, const QVariantMap &identity) { addEntry(path, true, identity); }
bool QueueModel::containsPath(const QString &path) const
{
    if (path.isEmpty()) return false;
    const QString normalized = normalizedPath(path);
    for (int row = 0; row < rowCount(); ++row)
        if (isWithin(normalized, item(row)->data(QueueRoles::Path).toString()) &&
            isWithin(item(row)->data(QueueRoles::Path).toString(), normalized)) return true;
    return false;
}
void QueueModel::removePath(const QString &path)
{
    if (path.isEmpty()) return;
    const QString normalized = normalizedPath(path);
    for (int row = 0; row < rowCount(); ++row) {
        const QString stored = item(row)->data(QueueRoles::Path).toString();
        if (isWithin(normalized, stored) && isWithin(stored, normalized)) {
            removeRow(row);
            return;
        }
    }
}
quint64 QueueModel::totalSize() const
{
    quint64 total = 0;
    for (int row = 0; row < rowCount(); ++row) {
        const auto *entry = item(row);
        const QString path = entry->data(QueueRoles::Path).toString();
        bool covered = false;
        for (int parent = 0; parent < rowCount(); ++parent) {
            if (parent == row || item(parent)->data(QueueRoles::EmptyOnly).toBool()) continue;
            if (isWithin(path, item(parent)->data(QueueRoles::Path).toString())) { covered = true; break; }
        }
        if (!covered) total += entry->data(QueueRoles::Size).toULongLong();
    }
    return total;
}
