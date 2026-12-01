# 内置视觉模型接入更新

已新增app/services/report_vision.py。TIANSUI_REPORT_OCR_ENDPOINT为空时走内置模型；非空仍走原外部适配服务。内置模式不使用TIANSUI_REPORT_OCR_TOKEN，不修改原身份凭据。

更新文件：app/services/report_vision.py、app/services/partner_report_ocr.py、requirements.txt；保留已部署app/api/partner_report_ocr.py及config/main注册。安装requirements后重启。新依赖pypdfium2负责PDF渲染，pypdf负责解析检查，Pillow负责图片处理，httpx负责模型请求。依赖均按需导入，不应因OCR依赖缺失阻断身份路由启动。

配置：TIANSUI_REPORT_OCR_ENABLED=true；TIANSUI_REPORT_OCR_ENDPOINT留空；复用RING_SIZE_VISION_API_KEY（为空则使用DASHSCOPE_API_KEY）、RING_SIZE_VISION_MODEL、RING_SIZE_VISION_BASE_URL。这些必须是当前服务商真实已开通的视觉模型配置。启用意味着报告页图片会发送至该供应商，应由部署者确认资料处理安排。不要把随机OCR token填为模型API key。

PDF最多20页，页面渲染最长边1800像素，图片按同一上限缩放；全部页面带页码发给模型以保留跨页上下文。模型结果严格契约校验，截断/非法格式失败，不返回半截成功；报告日期未识别为空。候选一律needs_review，标准代码和置信度置空，不声称模型置信度已校准。人工必须核对原文，禁止直接写成已复核数据。

模型调用总超时110秒（渲染在此前），代理读取超时建议至少180秒。20页密集报告仍可能超过模型能力或输出上限，此时明确失败，需要分份处理；没有准确率保障或生产并发验收。文件仅内存处理，不落磁盘。OCR路径不写客户健康记录。

验证：9项合成隔离测试通过，模型请求由MockTransport拦截，没有调用真实服务；多页图像请求及源页码有测试。当前环境尚未安装PDF渲染依赖，因此真实PDF渲染及真实模型准确率未验收，不声称可直接正式上线。部署后先用合成PDF与图片验收；没有自动安装付费服务或外传真实附件。

回滚：关闭TIANSUI_REPORT_OCR_ENABLED后重启；原身份接口不受该开关影响。

---
以下为初始接口契约，关于“只有外部适配层”的说明已被上文更新覆盖。

# 报告OCR适配接口（待服务配置与完整验收）

正式后端本地实现，未部署。没有使用真实报告，没有调用外部服务。现有聊天/戒指尺寸视觉配置不代表体检OCR能力，未复用其密钥。

POST /openapi/v1/tiansui/report-ocr；Authorization沿用专用天岁服务凭据，另须TIANSUI_REPORT_OCR_ENABLED=true明确开放OCR用途。Content-Type为application/pdf、image/png、image/jpeg；X-Request-ID为8至64位字母数字下划线连字符。正文为原始文件字节，不传客户内部ID、姓名、电话或文件URL。10MiB、20页、图片2500万像素限制。

同步接口，45秒上游超时，响应最大4MiB。不保存报告、结果或客户记录；内存随请求释放，无磁盘临时文件。相同请求ID允许重试，每次重新识别，无写入副作用，但不保证供应商输出相同或避免重复计费；CRM必须按请求ID去重候选保存。本版没有异步任务或持久幂等缓存。

环境名称：TIANSUI_REPORT_OCR_ENABLED、TIANSUI_REPORT_OCR_ENDPOINT、TIANSUI_REPORT_OCR_TOKEN。endpoint由运维固定配置HTTPS，不接受调用方URL，不跟随重定向。服务配置表示运维明确批准向此服务传文件；当前未配置未外传。需要网络出口白名单限定该供应商。

适配服务接收同样原始正文、Content-Type、X-Request-ID和独立Bearer token。返回JSON：engine_version、template_version、institution可空、report_date可空、items数组、imaging_text数组。items字段见app/services/partner_report_ocr.py Candidate模型；必须保留original_name、value_text、source_page、source_text原文定位，numeric_value/unit/reference_text/standard_code等可空。影像包含modality、findings、conclusion、source_page、source_text，和检验指标分开。后端强制needs_review=true，不推断阈值、不填缺失0，不用上传日期替代报告日期。CRM必须人工校对后才保存已复核数据。

状态：200 candidates，400非法文件/请求，403未开放OCR，413超限，422不支持/无可提取候选/未装PDF解析器，502上游失败或结果契约错误；专用鉴权未配置503、无效凭据401。无文字扫描应由已配置引擎OCR，不能输出假成功。

部署：app/core/config.py、app/main.py、app/api/partner_report_ocr.py、app/services/partner_report_ocr.py、requirements.txt；新增pypdf>=5,<7依赖，Pillow已在当前环境存在，部署应确认依赖。无数据库迁移。宝塔先安装审核依赖，默认保持开关false，配置经过批准的服务再重启验收。回滚关闭开关即可阻止OCR调用，或回退以上文件。原始文件继续保存在CRM private_reports，本任务未修改CRM目录。

当前仅6项合成隔离测试通过及语法编译。仍需真实可配置服务后的准确率、扫描、多页跨页表、完整PDF解析与生产并发/限流验收；未声称本期全部完成。不能直接作为已验收OCR上线。
