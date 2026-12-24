(() => {
  const DB_NAME = "crisissync-offline";
  const STORE = "reports";

  function openDb() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(STORE)) {
          const store = db.createObjectStore(STORE, { keyPath: "id" });
          store.createIndex("status", "status", { unique: false });
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  function tx(db, mode, action) {
    return new Promise((resolve, reject) => {
      const transaction = db.transaction(STORE, mode);
      const request = action(transaction.objectStore(STORE));
      transaction.oncomplete = () => resolve(request?.result);
      transaction.onerror = () => reject(transaction.error || request?.error);
      transaction.onabort = () => reject(transaction.error);
    });
  }

  async function put(report) {
    // PII, access credentials, and risk judgements are never kept in IndexedDB.
    if (report?.data) {
      report = { ...report, data: { ...report.data } };
      for (const key of ["reporter_name", "reporter_phone", "reporter_demo_id", "reporter_residence_area", "access_code"]) delete report.data[key];
    }
    const db = await openDb();
    await tx(db, "readwrite", store => store.put(report));
    db.close();
  }
  async function remove(id) {
    const db = await openDb();
    await tx(db, "readwrite", store => store.delete(id));
    db.close();
  }
  async function all() {
    const db = await openDb();
    const reports = await tx(db, "readonly", store => store.getAll());
    db.close();
    return reports.map(report => {
      const data = { ...(report.data || {}) };
      for (const key of ["reporter_name", "reporter_phone", "reporter_demo_id", "reporter_residence_area", "access_code"]) delete data[key];
      return { ...report, data };
    });
  }
  window.CrisisSyncOffline = { put, remove, all };
})();
