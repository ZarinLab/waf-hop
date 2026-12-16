import fs from 'fs';

function admitted(r) {
    try {
        const local = fs.readFileSync('/run/hop-admitted', 'utf8').trim();
        const shared = fs.readFileSync('/state/verified', 'utf8').trim().split(' ');
        const age = Date.now() - Number(shared[1]);
        if (local.length === 36 && shared.length === 2 && shared[0] === local &&
            /^[0-9]+$/.test(shared[1]) &&
            age >= 0 && age < 75000) {
            return 'yes';
        }
    } catch (err) {
        return 'no';
    }
    return 'no';
}

export default { admitted };
