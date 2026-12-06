#include "diskmodel.h"
#include "analysis/diskscanner.h"

#include <QDir>
#include <QFileInfo>
#include <QIcon>
#include <QMimeData>
#include <QThreadPool>
#include <algorithm>
#include <limits>

QString formatSize(quint64 size)
{
    static const char *units[] = {"B", "KB", "MB", "GB", "TB", "PB"};
    double value = static_cast<double>(size);
    int unit = 0;
    while (value >= 1024 && unit < 5) { value /= 1024; ++unit; }
    return QString::number(value, 'f', unit == 0 ? 0 : 1) + " " + units[unit];
}

DiskTree::DiskTree(qsizetype entryCount)
{
    if (entryCount > 0)
        for (auto &table : paths_) table.reserve(entryCount / paths_.size() + 1);
}

size_t DiskTree::pathTable(const QString &path)
{
    constexpr int bits = 6;
    static_assert(pathTableCount == (1U << bits));
    return qHash(path) >> (std::numeric_limits<size_t>::digits - bits);
}

const DiskNode *DiskTree::find(const QString &path) const
{
    return paths_[pathTable(path)].value(path);
}

bool DiskTree::remember(const DiskNode *node)
{
    if (node->path.isEmpty()) return false;
    auto &table = paths_[pathTable(node->path)];
    if (table.contains(node->path)) return false;
    table.insert(node->path, node);
    return true;
}

void DiskTree::forget(const QString &path)
{
    paths_[pathTable(path)].remove(path);
    emptyFolders.remove(path);
}

qsizetype DiskTree::pathCount() const
{
    qsizetype total = 0;
    for (const auto &table : paths_) total += table.size();
    return total;
}

std::shared_ptr<DiskTree> indexDiskTree(const std::shared_ptr<DiskNode> &root, qsizetype entryCount)
{
    if (!root) return {};
    // A large snapshot may be released by the UI when a scan replaces it.
    auto tree = std::shared_ptr<DiskTree>(new DiskTree(entryCount), [](DiskTree *old) {
        if (old->pathCount() > 4096)
            QThreadPool::globalInstance()->start([old] { delete old; });
        else
            delete old;
    });
    tree->root = root;
    root->parent = nullptr;
    root->row = 0;
    std::vector<DiskNode *> pending{root.get()};
    while (!pending.empty()) {
        auto *node = pending.back();
        pending.pop_back();
        tree->remember(node);
        if (node != root.get() && node->emptyTree) tree->emptyFolders.insert(node->path, node->identity);
        int row = 0;
        for (const auto &child : node->children) {
            child->parent = node;
            child->row = row++;
            pending.push_back(child.get());
        }
    }
    return tree;
}

DiskModel::DiskModel(QObject *parent) : QAbstractItemModel(parent) {}

void DiskModel::setTree(const std::shared_ptr<DiskNode> &root)
{
    setSnapshot(indexDiskTree(root));
}

void DiskModel::setSnapshot(std::shared_ptr<DiskTree> tree)
{
    beginResetModel();
    tree_ = std::move(tree);
    endResetModel();
}

QModelIndex DiskModel::nodeIndex(const DiskNode *node) const
{
    return node ? createIndex(node->row, 0, node) : QModelIndex();
}

QModelIndex DiskModel::index(int row, int column, const QModelIndex &parent) const
{
    if (!hasIndex(row, column, parent)) return {};
    const auto *node = parent.isValid()
        ? static_cast<const DiskNode *>(parent.internalPointer())->children[row].get()
        : tree_->root.get();
    return createIndex(row, column, node);
}

QModelIndex DiskModel::parent(const QModelIndex &index) const
{
    if (!index.isValid()) return {};
    return nodeIndex(static_cast<const DiskNode *>(index.internalPointer())->parent);
}

int DiskModel::rowCount(const QModelIndex &parent) const
{
    if (!parent.isValid()) return tree_ ? 1 : 0;
    if (parent.column() != 0) return 0;
    return static_cast<int>(static_cast<const DiskNode *>(parent.internalPointer())->children.size());
}

int DiskModel::columnCount(const QModelIndex &) const
{
    return 2;
}

QVariant DiskModel::data(const QModelIndex &index, int role) const
{
    if (!index.isValid()) return {};
    const auto *node = static_cast<const DiskNode *>(index.internalPointer());
    if (index.column() == 1)
        return role == Qt::DisplayRole ? QVariant(formatSize(node->size)) : QVariant();
    switch (role) {
    case Qt::DisplayRole: return node->name;
    case Qt::DecorationRole: {
        static const QIcon folder(QStringLiteral(":/images/folder.png"));
        static const QIcon file(QStringLiteral(":/images/file.png"));
        if (node->synthetic) return {};
        return node->directory ? folder : file;
    }
    case Qt::ToolTipRole:
        if (node->synthetic) return tr("Volume usage that could not be attributed to scanned files");
        if (node->inaccessible) return tr("Some contents could not be read");
        return {};
    case DiskRoles::Path: return node->path;
    case DiskRoles::Size: return node->size;
    case DiskRoles::LogicalSize: return node->logicalSize;
    case DiskRoles::Directory: return node->directory;
    case DiskRoles::Inaccessible: return node->inaccessible;
    case DiskRoles::Synthetic: return node->synthetic;
    default: return {};
    }
}

QVariant DiskModel::headerData(int section, Qt::Orientation orientation, int role) const
{
    if (orientation == Qt::Horizontal && role == Qt::DisplayRole)
        return section == 0 ? tr("Name") : tr("Size");
    return QAbstractItemModel::headerData(section, orientation, role);
}

Qt::ItemFlags DiskModel::flags(const QModelIndex &index) const
{
    if (!index.isValid()) return Qt::NoItemFlags;
    auto flags = Qt::ItemIsEnabled | Qt::ItemIsSelectable;
    if (!static_cast<const DiskNode *>(index.internalPointer())->synthetic) flags |= Qt::ItemIsDragEnabled;
    return flags;
}

void DiskModel::beginScan(const QString &path)
{
    auto root = std::make_shared<DiskNode>();
    root->path = QDir::cleanPath(QDir(path).absolutePath());
    root->name = QFileInfo(root->path).fileName();
    if (root->name.isEmpty()) root->name = root->path;
    root->directory = true;
    setTree(root);
}

void DiskModel::appendScanBatch(const QList<ScanNodeUpdate> &batch)
{
    if (!tree_) return;
    QHash<DiskNode *, QPair<quint64, quint64>> addedSizes;
    for (qsizetype first = 0; first < batch.size();) {
        const auto &path = batch[first].parentPath;
        qsizetype end = first + 1;
        while (end < batch.size() && batch[end].parentPath == path) ++end;
        const auto parentIndex = indexForPath(path);
        if (parentIndex.isValid()) {
            auto *parent = static_cast<DiskNode *>(parentIndex.internalPointer());
            QList<std::shared_ptr<DiskNode>> children;
            quint64 size = 0;
            quint64 logicalSize = 0;
            for (qsizetype i = first; i < end; ++i) {
                const auto &node = batch[i].node;
                if (!node || !tree_->remember(node.get())) continue;
                children.append(node);
                if (!node->directory) {
                    size += node->size;
                    logicalSize += node->logicalSize;
                }
            }
            if (!children.isEmpty()) {
                const int row = rowCount(parentIndex);
                beginInsertRows(parentIndex, row, row + children.size() - 1);
                for (const auto &node : children) {
                    node->parent = parent;
                    node->row = static_cast<int>(parent->children.size());
                    parent->children.push_back(node);
                }
                endInsertRows();
                for (auto *ancestor = parent; ancestor && (size || logicalSize);
                     ancestor = ancestor->parent) {
                    auto &added = addedSizes[ancestor];
                    added.first += size;
                    added.second += logicalSize;
                }
            }
        }
        first = end;
    }
    for (auto it = addedSizes.cbegin(); it != addedSizes.cend(); ++it) {
        auto *node = it.key();
        node->size += it.value().first;
        node->logicalSize += it.value().second;
        const auto index = nodeIndex(node);
        emit dataChanged(index, index.siblingAtColumn(1), {Qt::DisplayRole, DiskRoles::Size, DiskRoles::LogicalSize});
    }
}

QModelIndex DiskModel::indexForPath(const QString &path) const
{
    return tree_ ? nodeIndex(tree_->find(QDir::fromNativeSeparators(QDir::cleanPath(path)))) : QModelIndex();
}

bool isSmallSlice(quint64 size, quint64 total)
{
    return total > 0 && static_cast<double>(size) / total < .015;
}

quint64 smallSliceTotal(const QModelIndex &directory)
{
    if (!directory.isValid()) return 0;
    const auto total = directory.data(DiskRoles::Size).toULongLong();
    quint64 smallTotal = 0;
    for (int row = 0; row < directory.model()->rowCount(directory); ++row) {
        const auto child = directory.model()->index(row, 0, directory);
        const auto size = child.data(DiskRoles::Size).toULongLong();
        if (isSmallSlice(size, total) && !child.data(DiskRoles::Synthetic).toBool()) smallTotal += size;
    }
    return smallTotal;
}

bool DiskModel::removePaths(const QStringList &paths, QMap<QString, quint64> &categories)
{
    if (!tree_) return false;
    for (const auto &path : paths) {
        const auto index = indexForPath(path);
        if (!index.isValid()) {
            tree_->emptyFolders.remove(path);
            continue;
        }
        auto *node = static_cast<DiskNode *>(index.internalPointer());
        auto *parentNode = node->parent;
        if (!parentNode) {
            setSnapshot({});
            for (auto &size : categories) size = 0;
            return false;
        }
        const auto parentIndex = nodeIndex(parentNode);
        auto &siblings = parentNode->children;
        const int row = node->row;
        const auto removed = siblings[row];
        beginRemoveRows(parentIndex, row, row);
        siblings.erase(siblings.begin() + row);
        for (size_t i = row; i < siblings.size(); ++i) siblings[i]->row = static_cast<int>(i);
        endRemoveRows();

        std::vector<const DiskNode *> pending{removed.get()};
        while (!pending.empty()) {
            const auto *entry = pending.back();
            pending.pop_back();
            if (!entry->path.isEmpty()) tree_->forget(entry->path);
            if (!entry->directory && !entry->synthetic) {
                auto &category = categories[fileCategory(entry->path)];
                category -= qMin(category, entry->size);
            }
            for (const auto &child : entry->children) pending.push_back(child.get());
        }

        for (auto *ancestor = parentNode; ancestor; ancestor = ancestor->parent) {
            ancestor->size -= removed->size;
            ancestor->logicalSize -= removed->logicalSize;
            if (!ancestor->emptyTree) {
                updateEmptyTree(*ancestor);
                if (ancestor->emptyTree && ancestor->parent)
                    tree_->emptyFolders.insert(ancestor->path, ancestor->identity);
            }
            if (auto *grandparent = ancestor->parent) {
                auto &peers = grandparent->children;
                const auto from = peers.begin() + ancestor->row;
                const auto to = std::lower_bound(from + 1, peers.end(), *from, largestDiskNodeFirst);
                if (to != from + 1) {
                    const auto grandparentIndex = nodeIndex(grandparent);
                    beginMoveRows(grandparentIndex, ancestor->row, ancestor->row, grandparentIndex, to - peers.begin());
                    std::rotate(from, from + 1, to);
                    for (auto it = from; it != to; ++it) (*it)->row = static_cast<int>(it - peers.begin());
                    endMoveRows();
                }
            }
            const auto changed = nodeIndex(ancestor);
            emit dataChanged(changed, changed.siblingAtColumn(1), {Qt::DisplayRole, DiskRoles::Size, DiskRoles::LogicalSize});
        }
    }
    return true;
}

QStringList DiskModel::mimeTypes() const { return {QStringLiteral("application/x-filedestroyer-path")}; }
QMimeData *DiskModel::mimeData(const QModelIndexList &indexes) const
{
    auto *data = new QMimeData;
    for (const auto &index : indexes) {
        if (index.column() == 0 && index.isValid() && !index.data(DiskRoles::Synthetic).toBool()) {
            data->setData(mimeTypes().first(), index.data(DiskRoles::Path).toString().toUtf8());
            break;
        }
    }
    return data;
}
Qt::DropActions DiskModel::supportedDragActions() const { return Qt::CopyAction; }
