const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('www/space/space.js', 'utf8').split('initialize().catch')[0];
const {state, appendRoomActions} = vm.runInNewContext(source + '\n({state, appendRoomActions})', {
    document: {createElement: tag => ({tag})}
});

for (const role of [null, 'student', 'teacher', 'admin']) {
    state.user = role && {role};
    state.loggedIn = !!role;
    for (const detail of [false, true]) {
        for (const [can_book, can_schedule] of [[true, true], [false, true], [false, false]]) {
            const nodes = [];
            appendRoomActions({append: node => nodes.push(node)}, {id: 42, can_book, can_schedule}, detail);
            const staff = role === 'teacher' || role === 'admin';
            assert.equal(nodes.length, staff ? 2 : 1);
            const expected = [role && can_book && '/booking/?space_id=42', can_schedule && '/course/?space_id=42'];
            nodes.forEach((node, i) => {
                if (expected[i]) assert.equal(node.href, expected[i]);
                else {
                    assert.equal(node.disabled, true);
                    assert.equal(node.href, undefined);
                }
            });
        }
    }
}
