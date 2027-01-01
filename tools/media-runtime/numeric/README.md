# NumPy 2.3.5 的 Windows x64 构建

本目录服务于源码构建。应用发布时只需保留对应的 [NumPy 及内含组件许可](../licenses/NumPy/LICENSE.txt) 和 `licenses/NumPy` 完整目录。发布包中的 Python 引导程序收集用到的模块，不需要附上第二份 wheel。

从 [NumPy 2.3.5 的 PyPI 发行源码](https://pypi.org/project/numpy/2.3.5/) 编译，沿用 BSD 3-Clause 条款。未修改 NumPy 源码。选用项目提供的内部线性代数实现，减少对机器上其他数值库的依赖。此路径对大型矩阵运算可能较慢，见 [NumPy 关于 BLAS 和 LAPACK 的构建说明](https://numpy.org/doc/2.3/building/blas_lapack.html)。HPR Studio 使用的特征提取和图像匹配另行做了实测。

## 重建

需要 Windows x64、CPython 3.12（含开发头文件和静态导入库）、可用的 pip、Microsoft C++ x64 编译工具及 Windows SDK。该脚本只在指定的新目录建立临时虚拟环境。清单内七个输入定向来自 PyPI，逐一检查大小及 SHA-256，不修改项目的 Python 环境。

```powershell
py -3.12 -I -B .\rebuild.py .\build-numeric
```

已有从 [输入清单](inputs.json) 取得的归档时，可改为离线构建。

```powershell
py -3.12 -I -B .\rebuild.py .\offline-numeric --offline --inputs .\inputs
```

检查新目录中的 `compile.log`、`wheels` 和 `build-info.json`。核实编译报告没有发现外部 BLAS 或 LAPACK，并保证 CPython ABI 和架构匹配。重新构建产物的二进制摘要可能不同。采用自行重建的 wheel 时应一并保存其对应的 `build-info.json`。本次交接的输入见 [构建元数据](build-info.json)。

## 使用边界

构建时只将经过校验的 wheel 解到 PyInstaller 的独立工作区。开发环境的 NumPy 轮子未改动。打包后需从系统获得兼容的 x64 Microsoft Visual C++ v14 运行库，其中包括 `msvcp140.dll`、`vcruntime140.dll` 和 `vcruntime140_1.dll`。本目录不提供这些文件。[Microsoft 官方部署说明](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170)
