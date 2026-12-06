#include "duplicatefinder.h"
#include <QCryptographicHash>
#include "platform/cleanup.h"
#include <QElapsedTimer>
#include <QFile>
#include <QHash>
#include <QThread>
#include <algorithm>

namespace {
void collectFiles(const std::shared_ptr<DiskNode> &node, QMap<quint64, QList<DuplicateFile>> &sizes,
                  const std::atomic_bool &cancelled)
{
    if (!node) return;
    std::vector<std::shared_ptr<DiskNode>> pending{node};
    while (!pending.empty() && !cancelled.load()) {
        auto current = pending.back();
        pending.pop_back();
        if (!current->directory && current->logicalSize > 0 && !current->inaccessible)
            sizes[current->logicalSize].append({current->path, current->size, current->logicalSize, current->identity});
        pending.insert(pending.end(), current->children.begin(), current->children.end());
    }
}
void recordError(DuplicateResult &result, const QString &path, const QString &reason)
{
    ++result.errorCount;
    result.errors.append(QStringLiteral("%1: %2").arg(path, reason));
}
QByteArray hashFile(const DuplicateFile &candidate, bool prefix, const std::atomic_bool &cancelled, DuplicateResult &result)
{
    if (captureIdentity(candidate.path) != candidate.identity) {
        recordError(result, candidate.path, QObject::tr("File changed since it was checked"));
        return {};
    }
    QFile file(candidate.path);
    if (!file.open(QIODevice::ReadOnly)) {
        recordError(result, candidate.path, file.errorString());
        return {};
    }
    QCryptographicHash hash(QCryptographicHash::Sha256);
    qint64 remaining = prefix ? 4096 : -1;
    while (!cancelled.load() && (remaining != 0)) {
        const qint64 count = remaining < 0 ? 65536 : qMin<qint64>(remaining, 65536);
        const QByteArray chunk = file.read(count);
        if (chunk.isEmpty()) {
            if (file.error() != QFileDevice::NoError) {
                recordError(result, candidate.path, file.errorString());
                return {};
            }
            break;
        }
        hash.addData(chunk);
        if (remaining > 0) remaining -= chunk.size();
    }
    if (cancelled.load()) return {};
    if (captureIdentity(candidate.path) != candidate.identity) {
        recordError(result, candidate.path, QObject::tr("File changed while being read"));
        return {};
    }
    return hash.result();
}
}

DuplicateResult findDuplicates(const std::shared_ptr<DiskNode> &root, const std::atomic_bool &cancelled,
                               const std::function<void(int, int, bool)> &progress)
{
    DuplicateResult result;
    QMap<quint64, QList<DuplicateFile>> sizes;
    collectFiles(root, sizes, cancelled);
    QList<QList<DuplicateFile>> candidates;
    int prefixTotal = 0;
    for (auto it = sizes.cbegin(); it != sizes.cend(); ++it) {
        if (it.value().size() < 2) continue;
        QList<DuplicateFile> group;
        for (auto file : it.value()) {
            if (cancelled.load()) return result;
            const auto current = captureIdentity(file.path);
            if (current.isEmpty() || current.value("directory").toBool() ||
                current.value("size").toULongLong() != file.logicalSize ||
                (!file.identity.isEmpty() && current != file.identity)) {
                recordError(result, file.path, QObject::tr("File is unavailable or has changed since the disk scan"));
                continue;
            }
            file.identity = current;
            group.append(std::move(file));
        }
        if (group.size() > 1) { prefixTotal += group.size(); candidates.append(group); }
    }
    sizes.clear();
    QList<QList<DuplicateFile>> fullCandidates;
    int done = 0;
    for (const auto &group : candidates) {
        QHash<QByteArray, QList<DuplicateFile>> hashes;
        for (const auto &candidate : group) {
            if (cancelled.load()) return result;
            const auto hash = hashFile(candidate, true, cancelled, result);
            if (!hash.isEmpty()) hashes[hash].append(candidate);
            if (progress) progress(++done, prefixTotal, true);
        }
        for (const auto &files : hashes) if (files.size() > 1) fullCandidates.append(files);
    }
    candidates.clear();
    int fullTotal = 0;
    for (const auto &group : fullCandidates) fullTotal += group.size();
    done = 0;
    for (const auto &group : fullCandidates) {
        QHash<QByteArray, QList<DuplicateFile>> hashes;
        for (const auto &candidate : group) {
            if (cancelled.load()) return result;
            const auto hash = hashFile(candidate, false, cancelled, result);
            if (!hash.isEmpty()) hashes[hash].append(candidate);
            if (progress) progress(++done, fullTotal, false);
        }
        for (auto files : hashes) {
            if (files.size() < 2) continue;
            std::sort(files.begin(), files.end(), [](const auto &a, const auto &b) { return a.path < b.path; });
            result.groups.append({files, files.first().logicalSize});
        }
    }
    std::sort(result.groups.begin(), result.groups.end(), [](const auto &a, const auto &b) {
        if (a.logicalSize != b.logicalSize) return a.logicalSize > b.logicalSize;
        return a.files.first().path < b.files.first().path;
    });
    return result;
}

DuplicateCheck::~DuplicateCheck()
{
    if (!worker_) return;
    cancel();
    worker_->wait();
    delete worker_;
}

void DuplicateCheck::start(const std::shared_ptr<DiskNode> &root)
{
    if (worker_ || !root) return;
    clear();
    cancelled_.store(false);
    auto result = std::make_shared<DuplicateResult>();
    worker_ = QThread::create([this, root, result] {
        QElapsedTimer timer;
        timer.start();
        *result = findDuplicates(root, cancelled_, [this, &timer](int count, int total, bool prefix) {
            if (timer.elapsed() < 150 && count != total) return;
            timer.restart();
            QMetaObject::invokeMethod(this, [this, count, total, prefix] {
                if (!cancelled_.load()) emit progress(count, total, prefix);
            }, Qt::QueuedConnection);
        });
    });
    connect(worker_, &QThread::finished, this, [this, result] {
        worker_->deleteLater();
        worker_ = nullptr;
        if (!cancelled_.load()) result_ = std::move(*result);
        emit finished();
    });
    emit started();
    worker_->start();
}

void DuplicateCheck::cancel()
{
    if (worker_) cancelled_.store(true);
}

void DuplicateCheck::prune(const std::function<bool(const QString &)> &keep)
{
    if (!result_) return;
    for (auto &group : result_->groups)
        group.files.removeIf([&keep](const DuplicateFile &file) { return !keep(file.path); });
    result_->groups.removeIf([](const DuplicateGroup &group) { return group.files.size() < 2; });
}
