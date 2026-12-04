# Public test fixtures / 公开测试夹具

`analysis.json` contains newly written text, invented word timings and sine-wave
acoustics. It contains no personal recording or exported user history. It tests
comparison, reporting and interaction contracts, not speech recognition or
pronunciation accuracy. Relative audio names are placeholders.

`syntax.json` records en_core_web_sm 3.8.0 token annotations for three newly
written unit-test sentences. Unit tests replay these annotations without
downloading a model; complete model inference has a separate acceptance command.

`lexicon.sql` is a small test-only subset of the pinned ECDICT and CMUdict sources
listed in `ptecoach/assets/lexicon-sources.json`. Their original MIT / CMU licenses
remain in `ptecoach/assets`. This subset is not the production dictionary.

夹具只验证工程行为，不用于证明模型准确率或学习效果；不含个人录音、历史记录或日志。
