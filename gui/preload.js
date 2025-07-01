const { contextBridge, ipcRenderer } = require('electron');

// Data API — index.html calls tokenguard.getData() for all dashboard data
contextBridge.exposeInMainWorld('tokenguard', {
  getData: () => ipcRenderer.invoke('get-data'),
});

// Neo-Noir spec API
contextBridge.exposeInMainWorld('electronAPI', {
  windowMinimize: () => ipcRenderer.invoke('window-minimize'),
  windowMaximize: () => ipcRenderer.invoke('window-maximize'),
  windowClose: () => ipcRenderer.invoke('window-close'),
});
