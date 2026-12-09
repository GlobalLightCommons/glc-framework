(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.GlcTemporal = api;
}(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const V = "dataset_file_variables_";
  const D = "dataset_file_datetime_";
  const types = ["date", "time", "datetime"];
  function variableFields(saved) {
    if (!types.includes(saved.type)) return {};
    const result = {[V + "format"]: saved.format || ""};
    if (saved.type === "datetime" || saved.type === "time" && (saved.timeStandalone === false || saved.timezone)) result[V + "timezone"] = saved.timezone || "";
    if (saved.type === "time") {
      if (typeof saved.timeStandalone === "boolean") result[V + "time_standalone"] = saved.timeStandalone;
      if (saved.timeStandalone === false) result[V + "date_column"] = saved.dateColumn || "";
    }
    return result;
  }
  function readVariable(v) {
    return {format: v[V+"format"] || "", timezone: v[V+"timezone"] || "",
      timeStandalone: v[V+"time_standalone"] ?? "", dateColumn: v[V+"date_column"] || ""};
  }
  function anchor(group) {
    const source = group.datetimeSource || "";
    const meta = {[D+"source"]: source, [D+"date"]: source === "collection" ? group.collectionDatetime || "" : group.datetimeDate || ""};
    if (source === "collection") {
      meta[D+"type"] = group.collectionType || "";
      meta[D+"dateformat"] = group.datetimeDateformat || "";
      if (group.collectionType === "datetime") meta[D+"timezone"] = group.collectionTimezone || "";
    } else if (source === "column" && group.datetimeTime) meta[D+"time"] = group.datetimeTime;
    return meta;
  }
  function inferType(format) {
    const f = String(format || "");
    const year = /YYYY|%[Yy]/.test(f), month = /MM|%[mbB]/.test(f), day = /DD|%d/.test(f);
    const hour = /HH|hh|%[HI]/.test(f), minute = /mm|%M/.test(f);
    if (!year || !(month && day || /%j/.test(f))) return "";
    if (hour && minute) return "datetime";
    if (!/%[HIMSpzZ]|HH|hh|mm|ss/.test(f)) return "date";
    return "";
  }
  function migrateGroup(group) {
    if (group.temporalVersion === 4) return group;
    // Keep source metadata/state in drafts and backups; never mutate the original input.
    if (!group.temporalMigrationOriginal) group.temporalMigrationOriginal = JSON.parse(JSON.stringify(group));
    group.temporalVersion = 4;
    group.temporalDefaults = group.temporalDefaults || {date: "", time: group.datetimeTimeformat || "", datetime: "", timezone: group.fileTimezone || ""};
    const kind = inferType(group.datetimeDateformat);
    if (kind) group.temporalDefaults[kind] = group.datetimeDateformat;
    if (group.datetimeSource === "collection") {
      group.collectionType = group.collectionType || kind;
      group.collectionTimezone = group.collectionTimezone || group.fileTimezone || "";
    } else if (group.datetimeSource === "column") {
      const date = group.variableState?.[group.datetimeDate];
      if (date && !types.includes(date.type)) {
        date.type = group.datetimeTime ? (kind === "date" ? "date" : "") : kind;
        date.format = group.datetimeDateformat || "";
        if (date.type === "datetime") date.timezone = group.fileTimezone || "";
      }
      const time = group.variableState?.[group.datetimeTime];
      if (time && !types.includes(time.type)) Object.assign(time, {type: "time", format: group.datetimeTimeformat || "", timezone: group.fileTimezone || "", timeStandalone: false, dateColumn: group.datetimeDate || ""});
    }
    return group;
  }
  function applyDefaults(group, columns, overwrite = false) {
    const defaults = group.temporalDefaults || {};
    columns.forEach(name => {
      const v = group.variableState?.[name];
      if (!v || !types.includes(v.type)) return;
      if ((overwrite || !v.format) && defaults[v.type]) v.format = defaults[v.type];
      if (v.type !== "date" && (overwrite || !v.timezone) && defaults.timezone) v.timezone = defaults.timezone;
    });
  }
  function renameColumn(group, oldName, newName) {
    if (!newName || group.columns.includes(newName)) throw new Error("Column names must be non-empty and unique");
    if (!group.columns.includes(oldName)) throw new Error("Column does not exist");
    group.columns = group.columns.map(name => name === oldName ? newName : name);
    group.variableState[newName] = group.variableState[oldName]; delete group.variableState[oldName];
    for (const v of Object.values(group.variableState)) if (v.dateColumn === oldName) v.dateColumn = newName;
    if (group.datetimeDate === oldName) group.datetimeDate = newName;
    if (group.datetimeTime === oldName) group.datetimeTime = newName;
  }
  function issues(group) {
    const result = [], vars = group.variableState || {}, columns = group.columns || [];
    const zone = (value, label) => {try {if (!value) throw Error(); new Intl.DateTimeFormat("en", {timeZone:value});} catch {result.push(`${label}: a valid IANA timezone is required.`);}};
    if (new Set(columns).size !== columns.length) result.push("Column names must be unique.");
    for (const name of columns) {
      const v = vars[name] || {};
      if (!types.includes(v.type)) continue;
      if (!v.format) result.push(`${name}: temporal format is required.`);
      if (v.type === "datetime" || v.type === "time" && v.timeStandalone === false || v.type === "time" && v.timezone) zone(v.timezone, name);
      if (v.type === "time") {
        if (typeof v.timeStandalone !== "boolean") result.push(`${name}: choose whether this time belongs to a date column.`);
        if (v.timeStandalone === false && (!columns.includes(v.dateColumn) || vars[v.dateColumn]?.type !== "date")) result.push(`${name}: select a date variable in this file group.`);
      }
    }
    if (group.datetimeSource === "collection") {
      if (!["date", "datetime"].includes(group.collectionType)) result.push("Select date or datetime for the fixed collection value.");
      if (!group.collectionDatetime || !group.datetimeDateformat) result.push("Fixed collection value and format are required.");
      if (group.collectionType === "datetime") zone(group.collectionTimezone, "Collection datetime");
    } else if (group.datetimeSource === "column") {
      const date = vars[group.datetimeDate];
      if (!columns.includes(group.datetimeDate) || !["date", "datetime"].includes(date?.type)) result.push("Main timestamp must reference a date or datetime variable.");
      if (group.datetimeTime) {
        const time = vars[group.datetimeTime];
        if (!columns.includes(group.datetimeTime) || date?.type !== "date" || time?.type !== "time" || time.timeStandalone !== false || time.dateColumn !== group.datetimeDate) result.push("Main time must reference the selected main date and be declared paired.");
      }
    } else result.push("Select a main timestamp source.");
    return result;
  }
  return {types, variableFields, readVariable, anchor, inferType, migrateGroup, applyDefaults, renameColumn, issues};
}));
