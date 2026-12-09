# 12 — cc_deque/（cc_deque.c/.h + cc_common.c/.h）逐函数级

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

这是随仓库分发的 Collections-C 双端队列，文件头标明作者 Srđan Panić，许可为 LGPL 3.0 或后续版本（cc_deque.c:1-19）。`Makefile:25,35` 用 `find` 收集并编译目录下的 `.c` 文件。对基线源码检索 `cc_deque`、`cc_common` 和 `CC_Deque`，目录外无引用。以下记录该副本的实现及边界问题。

---

## 一、cc_common（公共层）

### cc_common.h（69 行）
- `enum cc_stat`（h:36-48）：`CC_OK=0`、`CC_ERR_ALLOC=1`、`CC_ERR_INVALID_CAPACITY=2`、`CC_ERR_INVALID_RANGE=3`、`CC_ERR_MAX_CAPACITY=4`、`CC_ERR_KEY_NOT_FOUND=6`、`CC_ERR_VALUE_NOT_FOUND=7`、`CC_ERR_OUT_OF_RANGE=8`、`CC_ITER_END=9`（**注意跳过了 5**）。
- `MAX_POW_TWO`（`cc_common.h:29-33`）由 `ARCH_64` 控制。定义时取 `((size_t) 1) << 63`，否则取 `((size_t) 1) << 31`。本归档基线的 `dial` 产物为 32 位 ARM hard-float ELF，工程未启用 `ARCH_64`，因此该宏取 2³¹。
- `CC_MAX_ELEMENTS=(size_t)-2`（h:50）；`INLINE`/`FORCE_INLINE` 跨编译器宏（h:52-62）；`CC_CMP_STRING=cc_common_cmp_str`（h:67）。

### cc_common.c（36 行）
- `int cc_common_cmp_str(const void *str1, const void *str2)`（c:33-36）：`return strcmp((const char*)str1,(const char*)str2)`。唯一函数。

---

## 二、cc_deque.c 结构与常量
- `struct cc_deque_s`（c:26-36）包含 `size`、`capacity`、`first`、`last`、`buffer` 和三个分配器回调。环形缓冲以 `first` 指向队首，`last` 表示下一次尾插的位置。容量字段取 2 的幂，以 `& (capacity-1)` 实现下标环绕。拷贝或缩容后 `last` 可能暂为 `capacity`，使用环形下标时需取掩码。
- `DEFAULT_CAPACITY=8`、`DEFAULT_EXPANSION_FACTOR=2`（c:23-24，后者定义但**全文件未使用**，扩容用硬编码 `<<1`）。

## 三、逐函数分析（cc_deque.c）

### 创建 / 配置 / 销毁
- **`cc_deque_new`**（c:51-56）：`cc_deque_conf_init` 填默认 conf → `cc_deque_new_conf`。
- **`cc_deque_new_conf`**（c:73-95）：`mem_calloc(1,sizeof)` 建结构（失败 `CC_ERR_ALLOC`）；`mem_alloc(conf->capacity*sizeof(void*))` 建 buffer（失败释放结构返回 ALLOC）；设分配器、`capacity=upper_pow_two(conf->capacity)`、`first=0`、`size=0`。
  - **容量分配与记录不一致**。`buffer` 按 `conf->capacity` 分配（c:80），`capacity` 取 `upper_pow_two(conf->capacity)`（c:88）。配置容量向上取整时，字段可能超过实际分配，后续访问可能越界。默认配置的 8 已是 2 的幂。实现也未像函数注释所说那样检查并返回 `CC_ERR_INVALID_CAPACITY`。
  - `last` 依赖配置的 `mem_calloc` 清零（c:75）。
- **`cc_deque_conf_init`**（c:102-108）：capacity=8，分配器=malloc/calloc/free。
- **`cc_deque_destroy`**（c:115-119）：free buffer + free 结构（不动元素）。
- **`cc_deque_destroy_cb`**（c:130-134）：先 `remove_all_cb(cb)` 逐元素回调（释放元素），再 destroy。

### 增
- **`cc_deque_add`**（c:146-149）：= `add_last`。
- **`cc_deque_add_first`**（c:160-170）：满则 `expand_capacity`（失败 ALLOC）；`first=(first-1)&(cap-1)` 前移，写入，size++。
- **`cc_deque_add_last`**（c:181-191）：满则扩容；写 `buffer[last]`，`last=(last+1)&(cap-1)`，size++。
- **`cc_deque_add_at`**（c:206-289）：要求 `index < size`，包括禁止从此接口在尾后追加。队列满时先扩容，再计算 `c=capacity-1` 及环形下标 `l`、`f`、`p`。`index==0` 转 `add_first`。代码另有 `index==c` 转 `add_last` 的分支，正常容量约束下，经过越界检查和扩容便无法到达。其余分支按下标选择移动前段或后段，用 `memmove` 腾位并处理环绕，最后写入 `buffer[p]` 并递增 `size`（c:225-286）。

### 删
- **`cc_deque_remove`**（c:332-341）：`index_of` 找到位置后转 `remove_at`，未找到时原样返回 `CC_ERR_OUT_OF_RANGE`。
- **`cc_deque_remove_at`**（c:356-422）：越界 OUT_OF_RANGE。index==0→remove_first，index==c→remove_last。否则按前/后半选 memmove 收缩（含环绕分段），`first`/`last` 相应内移，size--。
  - **中间删除的回填下标**（c:364-366,419-420）。待删除元素的物理下标为 `p`，实现从 `buffer[index]` 读取回填值。`first` 非 0 时，两者可能指向不同槽位。
- **`cc_deque_remove_first`**（c:435-448）：空 OUT_OF_RANGE；取 `buffer[first]`，`first=(first+1)&(cap-1)`，size--。
- **`cc_deque_remove_last`**（c:459-473）：空 OUT_OF_RANGE；`last=(last-1)&(cap-1)` 取值，size--。
- **`cc_deque_remove_all`**（c:482-487）：first=last=size=0（不缩容，不释放元素）。
- **`cc_deque_remove_all_cb`**（c:498-502）：先 `foreach(cb)` 逐元素回调，再 remove_all。

### 查
- **`cc_deque_get_at`**（c:515-523）：`i=(first+index)&(cap-1)`，`*out=buffer[i]`。
  - **逻辑边界判断**（c:517-522）。只拒绝 `index > size`，令 `index==size` 仍返回 `CC_OK`。该下标超出元素范围，掩码计算后可读到空槽或其他元素。
- **`cc_deque_get_first`**（c:534-541）/ **`cc_deque_get_last`**（c:552-560）：空 OUT_OF_RANGE，否则取头/尾。
- **`cc_deque_contains`**（c:710-721）：遍历环形，指针相等计数。
- **`cc_deque_contains_value`**（c:733-744）：同上但用 `cmp()==0`。
- **`cc_deque_index_of`**（c:757-769）：首个匹配返回其逻辑 index 与 CC_OK，否则 OUT_OF_RANGE。
- **`cc_deque_size`**（c:779-782）/ **`cc_deque_capacity`**（c:793-796）/ **`cc_deque_get_buffer`**（c:807-810）：返回字段/底层 buffer（const）。

### 替换 / 拷贝 / 变换
- **`cc_deque_replace_at`**（c:305-318）：越界 OUT_OF_RANGE；`i=(first+index)&(cap-1)`，可选回填旧值，写新值。（此函数用环形下标 i 正确，与 remove_at 的 c:366 缺陷对比可见）。
- **`cc_deque_copy_shallow`**（c:575-599）：分配同容量新结构+buffer，`copy_buffer(NULL)` 浅拷并**重新对齐**（first=0,last=size）。
- **`cc_deque_copy_deep`**（c:616-642）：同上。非空 `cp` 时逐元素使用其返回值作为副本，空 `cp` 转为浅拷贝，未验证逐元素返回值。
- **`cc_deque_trim_capacity`**（c:653-676）：容量==size 直接 OK；`new=upper_pow_two(size)`，等于当前则 OK；否则分配新 buffer、copy_buffer 对齐、释放旧、更新字段。
- **`cc_deque_reverse`**（c:683-700）：按环形下标从两端交换。循环条件 `i < (s-1)/2` 在偶数长度时漏掉最中间一对，空队列的 `s-1` 会发生无符号回绕（c:685-692）。
- **`cc_deque_foreach`**（c:819-827）：对每环形元素调 `fn`。
- **`cc_deque_filter_mut`**（c:840-858）：空 OUT_OF_RANGE；边遍历边 `remove_at` 不满足 pred 的元素（remove 后 i 不增），原地过滤。
- **`cc_deque_filter`**（c:874-896）：空队列返回 `CC_ERR_OUT_OF_RANGE`，创建新队列失败返回 `CC_ERR_ALLOC`，逐一加入匹配项。追加失败的状态被忽略，仍可带着不完整结果返回 `CC_OK`（c:886-895）。

### 内部辅助（static）
- **`copy_buffer`**（c:909-935）：`cp` 为空时，`last>first` 走单次 `memcpy`，否则按 `first` 到末尾和开头到 `last` 分两段复制。后者把 `first==last` 的空缓冲也按满缓冲处理，缩容目标可能没有足够空间。`cp` 非空时按 `size` 逐元素调用 `cp`。
- **`expand_capacity`**（c:948-968）：达 `MAX_POW_TWO` 返回 `CC_ERR_MAX_CAPACITY`；否则容量 `<<1`，`mem_calloc` 新 buffer，copy_buffer 对齐搬移，释放旧，重置 first=0/last=size。
- **`upper_pow_two`**（c:977-999）：≥MAX_POW_TWO 封顶；n==0 返回 2；否则位运算（Stanford bithacks）向上取 2 的幂。

### 迭代器（单）
- **`cc_deque_iter_init`**（c:1007-1012）：deque/index=0/last_removed=false。
- **`cc_deque_iter_next`**（c:1024-1040）：掩码后的 `last==first` 或 `index>=size` 时返回 `CC_ITER_END`，因此满队列也会直接结束。正常推进时返回当前元素、递增 `index` 并清除 `last_removed`。
- **`cc_deque_iter_remove`**（c:1058-1072）：`last_removed` 置位则返回 `CC_ERR_VALUE_NOT_FOUND`，否则调用 `remove_at(index)`，成功后 `index--` 并置位。`next()` 已将 `index` 移到下一项，该实现和函数注释所称的“删除上次返回的元素”有一位偏差。
- **`cc_deque_iter_add`**（c:1088-1095）：`add_at(index)`，成功后 `index++`。迭代到末尾后，`add_at` 拒绝尾后位置。
- **`cc_deque_iter_replace`**（c:1113-1116）：直接调用 `replace_at(index)`，同样会尝试操作下一项。
- **`cc_deque_iter_index`**（c:1130-1133）：返回 `index-1`（上一个 next 返回的元素下标）。

### 迭代器（zip 双队列）
- **`cc_deque_zip_iter_init`**（c:1142-1148）：d1/d2/index=0/last_removed=false。
- **`cc_deque_zip_iter_next`**（c:1160-1186）：任一队列的掩码后首尾下标相同或已遍历到 `size` 即返回 `CC_ITER_END`，同样把满队列判为结束。成功时输出一对元素、递增 `index` 并清除 `last_removed`。
- **`cc_deque_zip_iter_add`**（c:1201-1220）：`index` 达到任一队列的 `size` 就返回 `CC_ERR_OUT_OF_RANGE`。容量预检之后调用两次 `add_at()`，递增 `index` 并返回 `CC_OK`。
  - **预检与返回值**（c:1209-1219）。两个“队列已满且扩容失败”的条件以 `&&` 短路连接，只有两者同时成立才返回 `CC_ERR_ALLOC`。后续两次 `add_at()` 的返回值被忽略，可能只插入一侧却报告成功。
- **`cc_deque_zip_iter_remove`**（c:1234-1249）：`last_removed` 置位时返回 `CC_ERR_VALUE_NOT_FOUND`，其余情况检查 `index-1` 对两侧是否有效，分别删除后 `index--` 并置位。
- **`cc_deque_zip_iter_replace`**（c:1263-1272）：越界检查；两 `replace_at(index-1)`。
- **`cc_deque_zip_iter_index`**（c:1281-1284）：返回 `index-1`。

## 四、头文件宏
- `CC_DEQUE_FOREACH`（cc_deque.h:142-149）：包一层 iter 遍历。
- `CC_DEQUE_FOREACH_ZIP`（cc_deque.h:152-160）：变量声明和 `next` 调用使用的标识符以 `...883b3` 结尾，`init` 调用漏写了最后的 `3`。该宏在基线中未展开。

## 五、结论
- 基线中未发现 `dial` 的业务调用，整目录可作为未用代码清理。Makefile 按文件扫描，无需另改源文件列表。
- 本篇的容量、索引、迭代器和宏问题来自随仓库分发的源码，未核对其他 Collections-C 版本。
