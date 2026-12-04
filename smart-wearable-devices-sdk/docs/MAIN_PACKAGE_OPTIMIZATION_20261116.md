# WeChat Mini Program main package optimization

Product: WeChat Mini Program frontend, E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk. No backend or packaged App changes.

The release artifact patch now invokes scripts/optimize-mp-subpackages.mjs. The optimizer follows static JS requires, component JSON, stylesheet imports and WXML includes from app/main pages and each subpackage. Dependencies only used by subpackages are copied into their respective __shared directories, references are rewritten, and original main-package copies are removed. Dependencies required by main pages that originated under a source subpackage are hoisted into __main_shared. Shared main dependencies stay in main. Routes and business behavior are retained. Missing dependencies or main-to-subpackage references fail the build. Empty component stylesheets are optional.

Additional no-reference static assets are pruned with existing reference guards. Two PNG assets (bg01.png and ai-health-agent-blue.png) were palette-compressed without changing dimensions or transparency intent; combined reduction 59,943 bytes. The morning-lake image was left unchanged because recompression did not help.

Validation: node tests/mp-subpackage-relocation.test.mjs passed (subpackage relocation, shared main dependencies, component hoisting, omitted empty CSS); node tests/compact-scan-reconnect.test.mjs passed. npm run build:mp-weixin and node scripts/verify-mp-weixin-artifact.mjs passed. Final main package 1,889,408 bytes, headroom 207,744 bytes below 2,097,152. Actual WeChat preview/upload package size and native UI remain to be verified; not uploaded.
