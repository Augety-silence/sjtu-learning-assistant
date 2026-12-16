/* 真实公开问卷内容；仅保留展示与校验字段，不含平台提交凭证。 */
(function () {
  "use strict";
  const data = {
  "id": 163060,
  "alias": "5rTAhgfJ",
  "title": "上海高校咖啡消费与校园学期卡调研问卷",
  "description": [
    "同学您好！本问卷了解上海高校在读学生的咖啡消费与校园优惠偏好。请根据实际情况回答；后面的方案均为研究假设。参与自愿，无需填写姓名或联系方式，您可随时停止填写。",
    "杯数只计本人购买并饮用的咖啡，未来一学期按120天估计。金额以人民币元计，均价只计饮品费用。各方案独立与维持现行9.9元等常态优惠比较，互不叠加。请回答适用于自己的问题。",
    "心理价位含义：太便宜＝低到担心质量或权益可靠性、不愿购买；划算＝价格合适；偏贵＝有些贵但仍可能购买；太贵＝不会购买。"
  ],
  "question_count": 22,
  "source_url": "https://wj.sjtu.edu.cn/q/5rTAhgfJ",
  "source_api": "https://wj.sjtu.edu.cn/api/v1/public/questionnaire/5rTAhgfJ/get?preview=false",
  "source_updated_at": "2026-12-15T18:22:03.121+08:00",
  "verified_on": "2026-12-15",
  "show_index": false,
  "questions": [
    {
      "id": 10836480,
      "type": 1,
      "required": true,
      "rank": 1,
      "title": "每月生活费预算（元）",
      "hint": "请输入数字",
      "description": "请填整百金额，例如2000、2500、3000。",
      "visible_logic": null,
      "option": {
        "regex": "^(?:0|[1-9][0-9]*00)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836481,
      "type": 1,
      "required": true,
      "rank": 2,
      "title": "未来120天预计在校天数（天）",
      "hint": "请输入数字",
      "description": "请填写0至120的整数。",
      "visible_logic": null,
      "option": {
        "regex": "^(?:0|[1-9][0-9]?|1[01][0-9]|120)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836482,
      "type": 3,
      "required": true,
      "rank": 3,
      "title": "近30天瑞幸咖啡消费杯数",
      "hint": "请选择",
      "description": "只计您本人购买并饮用的咖啡。",
      "visible_logic": null,
      "option": {
        "type": 1,
        "vertical": true,
        "items": [
          {
            "value": "option1",
            "title": "0杯"
          },
          {
            "value": "option2",
            "title": "1杯"
          },
          {
            "value": "option3",
            "title": "2杯"
          },
          {
            "value": "option4",
            "title": "3杯"
          },
          {
            "value": "option5",
            "title": "4杯及以上"
          }
        ]
      }
    },
    {
      "id": 10836483,
      "type": 1,
      "required": true,
      "rank": 4,
      "title": "近30天瑞幸咖啡准确杯数",
      "hint": "请输入数字",
      "description": "如选择4杯及以上，请填写准确杯数。",
      "visible_logic": [
        [
          {
            "question_id": 10836482,
            "type": "only_choose",
            "value": "option5"
          }
        ]
      ],
      "option": {
        "regex": "^(?:[4-9]|[1-9][0-9]+)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836484,
      "type": 3,
      "required": true,
      "rank": 5,
      "title": "近30天是否购买并饮用其他品牌咖啡",
      "hint": "请选择",
      "description": "其他品牌合计，不包含瑞幸。",
      "visible_logic": null,
      "option": {
        "type": 1,
        "vertical": true,
        "items": [
          {
            "value": "option1",
            "title": "是"
          },
          {
            "value": "option2",
            "title": "否"
          }
        ]
      }
    },
    {
      "id": 10836485,
      "type": 1,
      "required": true,
      "rank": 6,
      "title": "近30天其他品牌咖啡合计杯数",
      "hint": "请输入数字",
      "description": "如果购买过，请填写合计杯数。",
      "visible_logic": [
        [
          {
            "question_id": 10836484,
            "type": "only_choose",
            "value": "option1"
          }
        ]
      ],
      "option": {
        "regex": "^[1-9][0-9]*$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836486,
      "type": 1,
      "required": true,
      "rank": 7,
      "title": "近30天瑞幸每杯平均实付价（元/杯）",
      "hint": "请输入数字",
      "description": "近30天购买并饮用过瑞幸咖啡的同学填写。优惠后的平均实付价只计饮品，不包含会员卡费。",
      "visible_logic": [
        [
          {
            "question_id": 10836482,
            "type": "not_choose",
            "value": "option1"
          }
        ]
      ],
      "option": {
        "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836487,
      "type": 1,
      "required": true,
      "rank": 8,
      "title": "近30天其他品牌每杯平均实付价（元/杯）",
      "hint": "请输入数字",
      "description": "近30天购买并饮用过其他品牌咖啡的同学填写。按其他品牌总实付金额÷总杯数计算，只计饮品费用。",
      "visible_logic": [
        [
          {
            "question_id": 10836484,
            "type": "only_choose",
            "value": "option1"
          }
        ]
      ],
      "option": {
        "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836488,
      "type": 10,
      "required": true,
      "rank": 9,
      "title": "购买咖啡的考虑因素",
      "hint": "请每行选择一项",
      "description": "以下因素对您购买咖啡有多重要？平时不喝咖啡也可按您可能购买时的考虑作答。评价：1 完全不重要；2 不太重要；3 一般；4 比较重要；5 非常重要。",
      "visible_logic": null,
      "option": {
        "type": 0,
        "vertical": false,
        "items": [
          {
            "value": "row1",
            "title": "提神效果",
            "dataIndex": ""
          },
          {
            "value": "row2",
            "title": "快速补给",
            "dataIndex": ""
          },
          {
            "value": "row3",
            "title": "口味稳定",
            "dataIndex": ""
          },
          {
            "value": "row4",
            "title": "停留空间",
            "dataIndex": ""
          },
          {
            "value": "row5",
            "title": "品牌审美",
            "dataIndex": ""
          },
          {
            "value": "row6",
            "title": "同伴社交",
            "dataIndex": ""
          }
        ],
        "columns": [
          {
            "value": "option1",
            "title": "1 完全不重要",
            "dataIndex": ""
          },
          {
            "value": "option2",
            "title": "2 不太重要",
            "dataIndex": ""
          },
          {
            "value": "option3",
            "title": "3 一般",
            "dataIndex": ""
          },
          {
            "value": "option4",
            "title": "4 比较重要",
            "dataIndex": ""
          },
          {
            "value": "option5",
            "title": "5 非常重要",
            "dataIndex": ""
          }
        ]
      }
    },
    {
      "id": 10836489,
      "type": 10,
      "required": true,
      "rank": 10,
      "title": "价格与领券习惯",
      "hint": "请每行选择一项",
      "description": "您在多大程度上同意以下说法？评价：1 非常不同意；2 不太同意；3 既不同意也不反对；4 比较同意；5 非常同意。",
      "visible_logic": null,
      "option": {
        "type": 0,
        "vertical": false,
        "items": [
          {
            "value": "row1",
            "title": "如果其他品牌咖啡更便宜，我会考虑更换购买品牌。",
            "dataIndex": ""
          },
          {
            "value": "row2",
            "title": "购买咖啡前，我习惯查看优惠券或比较不同品牌的实付价。",
            "dataIndex": ""
          }
        ],
        "columns": [
          {
            "value": "option1",
            "title": "1 非常不同意",
            "dataIndex": ""
          },
          {
            "value": "option2",
            "title": "2 不太同意",
            "dataIndex": ""
          },
          {
            "value": "option3",
            "title": "3 既不同意也不反对",
            "dataIndex": ""
          },
          {
            "value": "option4",
            "title": "4 比较同意",
            "dataIndex": ""
          },
          {
            "value": "option5",
            "title": "5 非常同意",
            "dataIndex": ""
          }
        ]
      }
    },
    {
      "id": 10836490,
      "type": 8,
      "required": true,
      "rank": 11,
      "title": "单杯咖啡的心理价位（元）",
      "hint": "请填写各项数字",
      "description": "请分别填写以下四个心理价位，金额可以相同。",
      "visible_logic": null,
      "option": {
        "max_rows": 1,
        "columns": [
          {
            "title": "太便宜",
            "dataIndex": "field1",
            "required": true,
            "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$"
          },
          {
            "title": "划算",
            "dataIndex": "field2",
            "required": true,
            "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$"
          },
          {
            "title": "偏贵",
            "dataIndex": "field3",
            "required": true,
            "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$"
          },
          {
            "title": "太贵",
            "dataIndex": "field4",
            "required": true,
            "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$"
          }
        ]
      }
    },
    {
      "id": 10836491,
      "type": 8,
      "required": true,
      "rank": 12,
      "title": "学期卡一次性卡费的心理价位（元）",
      "hint": "请填写各项数字",
      "description": "假设有效120天，指定饮品7.9元/杯，最多48次，卡费另付。请分别填写以下四个心理价位，金额可以相同。",
      "visible_logic": null,
      "option": {
        "max_rows": 1,
        "columns": [
          {
            "title": "太便宜",
            "dataIndex": "field1",
            "required": true,
            "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$"
          },
          {
            "title": "划算",
            "dataIndex": "field2",
            "required": true,
            "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$"
          },
          {
            "title": "偏贵",
            "dataIndex": "field3",
            "required": true,
            "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$"
          },
          {
            "title": "太贵",
            "dataIndex": "field4",
            "required": true,
            "regex": "^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$"
          }
        ]
      }
    },
    {
      "id": 10836492,
      "type": 1,
      "required": true,
      "rank": 13,
      "title": "维持现行优惠：未来120天瑞幸消费计划（杯）",
      "hint": "请输入数字",
      "description": "假设不推出新的校园方案，现有9.9元等常态优惠维持不变。您预计购买多少杯瑞幸咖啡？没有消费填0。",
      "visible_logic": null,
      "option": {
        "regex": "^(?:0|[1-9][0-9]*)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836493,
      "type": 1,
      "required": true,
      "rank": 14,
      "title": "维持现行优惠：未来120天其他品牌消费计划（杯）",
      "hint": "请输入数字",
      "description": "同一情况下，您预计购买多少杯其他品牌咖啡？填写其他品牌合计杯数，没有消费填0。",
      "visible_logic": null,
      "option": {
        "regex": "^(?:0|[1-9][0-9]*)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836494,
      "type": 3,
      "required": true,
      "rank": 15,
      "title": "方案A：普惠学期卡是否采用",
      "hint": "请选择",
      "description": "29元开卡，指定饮品7.9元/杯，120天内最多48次，面向全体学生。您会支付29元开卡并采用该方案吗？",
      "visible_logic": null,
      "option": {
        "type": 1,
        "vertical": true,
        "items": [
          {
            "value": "option1",
            "title": "是"
          },
          {
            "value": "option2",
            "title": "否"
          }
        ]
      }
    },
    {
      "id": 10836495,
      "type": 1,
      "required": true,
      "rank": 16,
      "title": "方案A：普惠学期卡消费计划（杯）",
      "hint": "请输入数字",
      "description": "采用方案A的同学填写。采用该方案后，未来120天预计购买的瑞幸总杯数是多少？总杯数可以超过优惠权益次数上限。",
      "visible_logic": [
        [
          {
            "question_id": 10836494,
            "type": "only_choose",
            "value": "option1"
          }
        ]
      ],
      "option": {
        "regex": "^(?:0|[1-9][0-9]*)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836496,
      "type": 3,
      "required": true,
      "rank": 17,
      "title": "方案B：定向学期卡是否采用",
      "hint": "请选择",
      "description": "29元开卡，指定饮品7.9元/杯，120天内最多48次，仅近30天瑞幸消费少于4杯的学生可参加。符合条件的同学回答：您会支付29元开卡并采用该方案吗？",
      "visible_logic": null,
      "option": {
        "type": 1,
        "vertical": true,
        "items": [
          {
            "value": "option1",
            "title": "是"
          },
          {
            "value": "option2",
            "title": "否"
          }
        ]
      }
    },
    {
      "id": 10836497,
      "type": 1,
      "required": true,
      "rank": 18,
      "title": "方案B：定向学期卡消费计划（杯）",
      "hint": "请输入数字",
      "description": "符合方案B参加条件且选择采用的同学填写。未来120天预计购买的瑞幸总杯数是多少？总杯数可以超过优惠权益次数上限。",
      "visible_logic": [
        [
          {
            "question_id": 10836496,
            "type": "only_choose",
            "value": "option1"
          }
        ]
      ],
      "option": {
        "regex": "^(?:0|[1-9][0-9]*)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836498,
      "type": 3,
      "required": true,
      "rank": 19,
      "title": "方案C：两次获客券是否采用",
      "hint": "请选择",
      "description": "无开卡费，前两杯指定饮品4.9元/杯，须在前30天使用，随后恢复现行优惠。实际活动面向近30天瑞幸消费少于4杯者；本题请所有同学假设自己已经获得该券。您会采用并使用至少一次优惠吗？",
      "visible_logic": null,
      "option": {
        "type": 1,
        "vertical": true,
        "items": [
          {
            "value": "option1",
            "title": "是"
          },
          {
            "value": "option2",
            "title": "否"
          }
        ]
      }
    },
    {
      "id": 10836499,
      "type": 1,
      "required": true,
      "rank": 20,
      "title": "方案C：两次获客券消费计划（杯）",
      "hint": "请输入数字",
      "description": "采用方案C的同学填写。未来120天预计购买的瑞幸总杯数是多少？",
      "visible_logic": [
        [
          {
            "question_id": 10836498,
            "type": "only_choose",
            "value": "option1"
          }
        ]
      ],
      "option": {
        "regex": "^(?:0|[1-9][0-9]*)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    },
    {
      "id": 10836500,
      "type": 3,
      "required": true,
      "rank": 21,
      "title": "方案D：联名尝鲜是否采用",
      "hint": "请选择",
      "description": "无开卡费，指定联名饮品单次减2元，120天内限1次，附赠联名小物，面向全体学生。您会采用并购买一次享受该优惠的联名饮品吗？",
      "visible_logic": null,
      "option": {
        "type": 1,
        "vertical": true,
        "items": [
          {
            "value": "option1",
            "title": "是"
          },
          {
            "value": "option2",
            "title": "否"
          }
        ]
      }
    },
    {
      "id": 10836501,
      "type": 1,
      "required": true,
      "rank": 22,
      "title": "方案D：联名尝鲜消费计划（杯）",
      "hint": "请输入数字",
      "description": "采用方案D的同学填写。未来120天预计购买的瑞幸总杯数是多少？",
      "visible_logic": [
        [
          {
            "question_id": 10836500,
            "type": "only_choose",
            "value": "option1"
          }
        ]
      ],
      "option": {
        "regex": "^(?:0|[1-9][0-9]*)$",
        "multiline": false,
        "max_length": 0,
        "type": 0
      }
    }
  ],
  "evidence_notes": [
    "题目、选项、正则校验与visible_logic来自公开填写页实际请求的公开GET接口；已核对填写页可见文本。",
    "方案B的参加条件写在说明中，公开配置未设置显隐条件；本试看忠实保留原页行为。",
    "原平台未配置心理价位递增校验；金额可相同，试看仅校验原平台非负金额格式。"
  ]
};
  function freeze(value) {
    if (value && typeof value === "object") { Object.values(value).forEach(freeze); Object.freeze(value); }
    return value;
  }
  window.__SJTU_SURVEY_DATA__ = freeze(data);
})();
