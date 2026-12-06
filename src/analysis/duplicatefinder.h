#pragma once
#include "disknode.h"
#include <QList>
#include <QObject>
#include <QStringList>
#include <atomic>
#include <functional>
#include <optional>

class QThread;

struct DuplicateFile {
    QString path;
    quint64 allocatedSize = 0;
    quint64 logicalSize = 0;
    QVariantMap identity;
};
struct DuplicateGroup {
    QList<DuplicateFile> files;
    quint64 logicalSize = 0;
};
struct DuplicateResult {
    QList<DuplicateGroup> groups;
    QStringList errors;
    quint64 errorCount = 0;
};
DuplicateResult findDuplicates(const std::shared_ptr<DiskNode> &root, const std::atomic_bool &cancelled,
                               const std::function<void(int, int, bool)> &progress = {});

class DuplicateCheck final : public QObject {
    Q_OBJECT
public:
    using QObject::QObject;
    ~DuplicateCheck() override;
    void start(const std::shared_ptr<DiskNode> &root);
    void cancel();
    void clear() { result_.reset(); }
    void prune(const std::function<bool(const QString &)> &keep);
    bool isRunning() const { return worker_ != nullptr; }
    const DuplicateResult *result() const { return result_ ? &*result_ : nullptr; }
signals:
    void started();
    void progress(int count, int total, bool prefix);
    void finished();
private:
    QThread *worker_ = nullptr;
    std::atomic_bool cancelled_ = false;
    std::optional<DuplicateResult> result_;
};
