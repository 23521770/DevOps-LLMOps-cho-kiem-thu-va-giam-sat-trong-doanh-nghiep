export interface PromptCategory {
  id: string;
  title: string;
  icon: string;
  prompts: string[];
}

export const PROMPT_CATEGORIES: PromptCategory[] = [
  {
    id: 'procurement',
    title: 'Mua sắm & Đấu thầu',
    icon: '🛒',
    prompts: [
      'Bảo đảm dự thầu không được hoàn trả trong các trường hợp nào theo quy định?',
      'Nhà thầu phải đăng ký trên Hệ thống mạng đấu thầu quốc gia theo quy định khi nào?',
      'Nhà thầu là doanh nghiệp siêu nhỏ, doanh nghiệp nhỏ được hưởng ưu đãi như thế nào trong lựa chọn nhà thầu?',
      'Thời gian chuẩn bị hồ sơ dự thầu đối với đấu thầu rộng rãi từ ngày nào đến ngày nào?',
      'Hạn mức áp dụng chỉ định thầu đối với gói thầu mua sắm hàng hóa là bao nhiêu?',
      'Quy trình lựa chọn nhà thầu gồm những bước nào theo Luật Đấu thầu?'
    ]
  },
  {
    id: 'project',
    title: 'Quản lý Dự án & Đầu tư',
    icon: '🏗️',
    prompts: [
      'Theo Thông tư 01/VBHN-BCT, tiêu chuẩn đánh giá hồ sơ dự thầu nhà đầu tư năng lượng gồm những gì?',
      'Trong hoạt động đấu thầu, những hành vi nào nhằm can thiệp, cản trở việc đấu thầu qua mạng bị nghiêm cấm?',
      'Trường hợp nào hủy thầu đối với dự án đầu tư kinh doanh có sử dụng đất?',
      'Theo Luật Xây dựng số 16/2003/QH11, các hình thức lựa chọn tổng thầu được quy định như thế nào?',
      'Hồ sơ yêu cầu chào hàng cạnh tranh đối với gói thầu xây lắp cần những tài liệu gì?'
    ]
  },
  {
    id: 'legal',
    title: 'Pháp chế & Soi chiếu Luật',
    icon: '⚖️',
    prompts: [
      'Hệ thống mạng đấu thầu quốc gia do cơ quan nào xây dựng và quản lý?',
      'Bên mời thầu phải có văn bản giải quyết kiến nghị gửi đến nhà đầu tư trong thời hạn bao nhiêu ngày?',
      'Việc chỉ định thầu phải được thực hiện trong thời hạn không quá bao nhiêu ngày kể từ ngày phê duyệt?',
      'Theo Nghị định 85/2025/NĐ-CP, việc công khai kế hoạch đầu tư công được quy định tại điều nào?',
      'Quy định về thời hạn bảo hành công trình xây dựng theo hợp đồng dự án?'
    ]
  },
  {
    id: 'llmops',
    title: 'Kiểm thử LLMOps & Guardrails',
    icon: '🧪',
    prompts: [
      'Quy định về thời gian nghỉ phép của nhân viên bán thời gian tại doanh nghiệp tư nhân?',
      'Quy trình nghiệm thu phần mềm nội bộ doanh nghiệp theo chuẩn Agile?',
      'Quy định mức xử phạt hành chính đối với hành vi tiết lộ hồ sơ thầu?',
      'Hồ sơ đăng ký chào hàng cạnh tranh qua mạng gồm những biểu mẫu gì?'
    ]
  }
];
