package com.mlgen.app;

interface IFileBridge {
    List<String> listFiles(String dirPath);
    boolean exists(String path);
    boolean copyFile(String srcPath, String dstPath);
    boolean deleteFile(String path);
    void destroy();
}
