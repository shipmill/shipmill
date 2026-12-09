### Changed

- A headless gate session, sandboxed or not, now denies `AskUserQuestion`, `CronCreate`, `CronDelete`, `ScheduleWakeup`, `RemoteTrigger`, `PushNotification`, and `Workflow` through one `--disallowedTools` list, `HEADLESS_DENIED`, which `shipmill verify`'s check reads too, so a user scope that allows them no longer lets an unattended session schedule, trigger, or notify; `SendMessage` and `ListAgents` stay allowed (D-162) (#2496)
