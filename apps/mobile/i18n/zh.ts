import type { Translation } from './en';

const zh: Translation = {
  common: {
    back: '返回',
  },
  tabs: {
    home: '首页',
    research: '研究',
    ai: 'AI',
    portfolio: '持仓',
  },
  settings: {
    title: '设置',
    language: '语言',
  },
  watchlist: {
    empty: '暂无自选股',
    search: '搜索',
    add: '加入自选',
    remove: '移出自选',
  },
  search: {
    placeholder: '搜索',
    noResults: '无结果',
    etf: 'ETF',
  },
  market: {
    dailyClose: '每日收盘 · {{date}} · {{source}}',
    noPrices: '暂无价格数据',
    adjusted: '已按拆股和分红调整',
    about: '简介',
    more: '展开',
    less: '收起',
    stats: {
      open: '开盘',
      previousClose: '昨收',
      high: '最高',
      low: '最低',
      yearHigh: '52周最高',
      yearLow: '52周最低',
      volume: '成交量',
      averageVolume: '平均成交量（3个月）',
    },
    ranges: {
      '1M': '1月',
      '3M': '3月',
      '6M': '6月',
      '1Y': '1年',
      '5Y': '5年',
    },
  },
  fundamentals: {
    title: '财务',
    annual: '年度',
    quarterly: '季度',
    yearLabel: '{{year}}财年',
    quarterLabel: '{{year}}财年{{quarter}}',
    source: '{{period}} · 截至 {{end}} · {{form}} 于 {{filed}} 提交 · {{source}}',
    metrics: {
      revenue: '营收',
      netIncome: '净利润',
      grossMargin: '毛利率',
      operatingMargin: '营业利润率',
      revenueGrowth: '营收同比增长',
      earningsGrowth: '净利润同比增长',
      eps: '每股收益（稀释）',
      freeCashFlow: '自由现金流',
      cash: '现金及现金等价物',
      longTermDebt: '长期债务',
      marketCap: '市值',
      shares: '已发行股数',
      pe: '市盈率（TTM）',
      priceToFcf: '市现率（TTM）',
    },
    filings: '财报文件',
    filing: {
      annual: '年报',
      quarterly: '季报',
      earnings: '业绩公告',
    },
  },
  errors: {
    serverUnreachable: '无法连接服务器',
    symbolNotFound: '未找到该代码',
    dataUnavailable: '行情数据暂不可用',
    financialsUnavailable: '财务数据暂不可用',
    quotaExceeded: '已达数据额度上限，请稍后再试',
    generic: '出现错误',
    retry: '重试',
  },
};

export default zh;
