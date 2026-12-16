"""Last-mile answer checks. Evidence is retained per part; status is not a model score."""
import re
from answers import fold, result
from question_parts import vehicle, driver_age, dat_requirements, learning_format, split_facets


def check(query, answer):
    q = fold(query)
    parts = []
    missing = list(answer['missing'])
    removed = []
    for part in answer['excerpts']:
        value = fold(part['excerpt'])
        wrong_actor = (vehicle(q) == 'moto' and 'nguoi dieu khien xe o to' in value
                       or vehicle(q) == 'car' and 'nguoi dieu khien xe mo to' in value)
        if wrong_actor and re.search(r'phat tien|bi tru diem|bi tuoc quyen', value):
            removed.append('Chế tài có chủ thể khác với phương tiện được hỏi')
            continue
        if not driver_age(q) and 'tuoi toi da cua nguoi lai' in value:
            removed.append('Tuổi trẻ được chở không phải tuổi tối đa của người lái xe')
            continue
        if dat_requirements(q) and not learning_format(q) and re.search(r'hinh thuc tap trung|dao tao tu xa|tu hoc co huong dan', value):
            removed.append('Hình thức học không trả lời số km, số giờ hoặc phiên DAT')
            continue
        parts.append(part)
    combined = fold(' '.join(p['excerpt'] for p in parts))
    # These are requirements of the raw question, not lookups into an answer key.
    for pattern, evidence, label in [
        (r'tru (?:bao nhieu |may )?diem|tru diem', r'bi tru diem.*\d+ diem', 'Số điểm và dẫn chiếu đến đúng hành vi'),
        (r'bao luu', r'bao luu', 'Điều kiện và thời hạn bảo lưu'),
        (r'chieu cao', r'chieu cao', 'Chiều cao, mốc đo và đơn vị'),
    ]:
        if re.search(pattern,q) and not re.search(evidence,combined):
            missing.append(label)
    for need in dat_requirements(q):
        # No preexisting typed table/DAT completeness certificate is available.
        # A format clause cannot satisfy numerical curriculum/valid-session data.
        expected='km' if 'km' in need else 'giờ' if 'Số giờ' in need else None
        covered=any(p.get('typed_table_evidence',{}).get('policy')=='tt35-training-table-row.v1'
                    and p['typed_table_evidence']['unit']==expected
                    and 'tren duong giao thong' in fold(p['typed_table_evidence']['indicator']) for p in parts) if expected else False
        if not covered:missing.append(need)
    # Naming a sign is not proof that its meaning was answered. Keep the
    # general road rule, but do not silently claim the sign-specific facet.
    for code in re.findall(r'\b[a-z]\.\d{3}[a-z]?\b',q):
        if code not in combined:
            missing.append('Ý nghĩa và điều kiện của biển '+code.upper()+' chưa được trích từ nguồn tương ứng')
    missing.extend(removed)
    missing = list(dict.fromkeys(missing))
    status = answer['status']
    if removed and not parts:
        status = 'related'
    elif missing and status == 'full':
        status = 'partial' if parts else 'related'
    elif parts and status == 'related':
        status = 'partial'
    message = answer['message']
    if missing and status != 'clarify':
        message = ('Các phần có căn cứ được trình bày dưới đây.' if parts
                   else 'Chưa đối chiếu được trích đoạn trực tiếp cho các phần được hỏi.')
    final = result(status,message,parts,missing)
    final['question_parts'] = split_facets(query)
    final['removed_inapplicable_count'] = len(removed)
    return final
