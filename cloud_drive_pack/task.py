from __future__ import annotations

from http_pack.task import HttpTask, HttpTaskStep

# 网盘任务复用 http_pack 的下载步骤，只改输出路径：多文件任务按 fileIndex
# 落到各自的相对路径，单文件任务写任务根路径。


class CloudDriveTaskStep(HttpTaskStep):
    @property
    def outputPath(self) -> str:
        if self.task.isOutputFolder and self.fileIndex is not None:
            return str(self.task.toFilePath(self.fileIndex))
        return super().outputPath


def buildCloudDriveTask(name: str, url: str, outputFolder) -> HttpTask:
    return HttpTask(name=name, url=url, packId="cloud_drive", outputFolder=outputFolder)


def buildCloudDriveStep(stepIndex: int, url: str, fileSize: int, headers: dict[str, str],
                        clientProfile: str, userAgent: str, subworkerCount: int,
                        canUseRangeRequests: bool, fileIndex: int | None = None) -> CloudDriveTaskStep:
    return CloudDriveTaskStep(
        stepIndex=stepIndex, fileIndex=fileIndex, url=url, fileSize=fileSize,
        headers=headers, clientProfile=clientProfile, userAgent=userAgent,
        subworkerCount=subworkerCount, canUseRangeRequests=canUseRangeRequests,
    )